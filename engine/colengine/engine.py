"""The class you use: step, run, look inside, change values and go back."""

import math
from difflib import get_close_matches

import numpy as np

from colfile import flatten
from colfile import fields as F

from .plan import Plan, dendrite_rows


class Engine:
    """A running network.

    chip: a path to a .col.json file. To run edits that are not saved, give the path they
    belong to and pass the edited chip as `unsaved`.
    models: neuron models written in Python, as {"name": Class}, for `plugin:name`.
    save_every, keep: how often a state is saved for going back, and for how long, in ms.
    """

    def __init__(self, chip, unsaved=None, models=None, save_every=10, keep=1000):
        self._plan = Plan(flatten(chip, unsaved), models or {})
        self._core = self._plan.core
        self.h = self._plan.h
        self.edits = []                 # every change made with set, oldest first
        self._undo = []
        self._save_every = max(1, self._steps(save_every))
        self._keep = self._steps(keep)
        self._states = {0: self._core.save()}

    # -- time ------------------------------------------------------------------

    @property
    def time(self):
        """Time so far, in ms."""
        return round(self._core.now * self.h, 9)

    def _steps(self, ms):
        return math.floor(ms / self.h + 0.5)

    def step(self, steps=1):
        """Move forward by whole time steps."""
        end = self._core.now + steps
        while self._core.now < end:
            now = self._core.now
            pause = min(end, (now // self._save_every + 1) * self._save_every)
            self._core.run(pause - now)
            if pause % self._save_every == 0:
                self._states[pause] = self._core.save()
                old = pause - self._keep - self._save_every
                self._states.pop(old if old > 0 else None, None)

    def run(self, ms):
        """Move forward by this many ms, rounded to whole steps."""
        self.step(self._steps(ms))

    def back(self, ms):
        """Rewind by this many ms. Changes made after that point are dropped."""
        target = self._core.now - self._steps(ms)
        if target < 0:
            raise ValueError(f"The network has only run for {self.time} ms.")
        saved = max(step for step in self._states if step <= target)
        edits = [edit for edit in self.edits if edit["step"] <= target]
        while self.edits and self.edits[-1]["step"] >= saved:
            self.edits.pop()
            self._undo.pop()()
        self._states = {step: state for step, state in self._states.items() if step <= saved}
        self._core.load(self._states[saved])
        self.play(edits[len(self.edits):])
        self.step(target - self._core.now)

    def play(self, edits):
        """Repeat a list of edits at the times they were made. The last one ends it."""
        for edit in edits:
            if edit["step"] < self._core.now:
                raise ValueError(f"An edit at {edit['step'] * self.h:g} ms is already in the past.")
            self.step(edit["step"] - self._core.now)
            self[edit["path"]].set(cells=edit["cells"], **edit["values"])

    # -- looking inside --------------------------------------------------------

    def __getitem__(self, path):
        plan = self._plan
        if path in plan.members:
            return PopulationView(self, path)
        if path in plan.wires:
            return WireView(self, path)
        if path in plan.devices:
            return DeviceView(self, path)
        known = [*plan.members, *plan.wires, *plan.devices]
        near = get_close_matches(str(path), known, n=1)
        raise KeyError(f'There is no "{path}".' + (f' Did you mean "{near[0]}"?' if near else ""))

    @property
    def paths(self):
        """The names of every population, part, wire and device."""
        return [*self._plan.members, *self._plan.wires, *self._plan.devices]

    @property
    def spikes(self):
        """Every spike so far, as {population: (times in ms, cells)}."""
        return {group["path"]: self[group["path"]].spikes for group in self._plan.flat["groups"]}

    def _log(self, path, cells, values, undo):
        plain = {key: value.tolist() if isinstance(value, np.ndarray) else value
                 for key, value in values.items()}
        cells = None if cells is None else np.atleast_1d(cells).tolist()
        self.edits.append({"step": self._core.now, "path": path, "cells": cells, "values": plain})
        self._undo.append(undo)


def check_values(name, bounds, values):
    """Stage 1's own bounds, for a number or an array."""
    problems = []
    for value in np.unique(np.asarray(values, float)):
        bounds.check(float(value), name, lambda code, path, message, fix="": problems.append(message))
    if problems:
        raise ValueError(f"{name}: {problems[0]}")


class PopulationView:
    """A population, a split one, or one part of it. Everything read is a copy."""

    def __init__(self, net, path):
        self._net, self.path = net, path
        self._landings = net._plan._landings(path)
        self._members = [p for p, _ in self._landings]
        self.cells = sum(p.cells for p in self._members)

    def __repr__(self):
        p = self._members[0]
        return f"<{self.path}: {self.cells} cells, {p.model}, {p.parts} parts, solver {p.solver}>"

    @property
    def solver(self):
        return self._members[0].solver

    @property
    def parts_v(self):
        """Voltages in mV, as cells by parts, with the soma first."""
        if len({p.parts for p in self._members}) > 1:
            raise ValueError(f"The parts of {self.path} have different numbers of dendrite pieces. "
                             "Look at one of them, such as " + self._members[0].path + ".")
        blocks = []
        for p in self._members:
            rows = self._net._core.values(p.number)
            blocks.append(np.vstack([rows[:1], rows[len(p.variables):]]).T)
        return np.vstack(blocks)

    @property
    def current(self):
        """Synaptic current onto the soma right now, in pA."""
        return np.concatenate([self._net._core.current(p.number)[0] for p in self._members])

    def _get(self, p, name):
        if name in p.variables:
            return self._net._core.values(p.number)[p.variables.index(name)]
        if name in p.settings:
            return p.settings[name].copy()
        if name in p.dendrite:
            value = p.dendrite[name]
            return np.full(p.cells, np.nan) if value is None else value.copy()
        known = [*p.variables, *p.settings, *p.dendrite]
        near = get_close_matches(name, known, n=1)
        raise AttributeError(f'{self.path} has no "{name}".' + (f' Did you mean "{near[0]}"?' if near else ""))

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return np.concatenate([self._get(p, name) for p in self._members])

    @property
    def spikes(self):
        """Every spike so far, as (times in ms, cells), in order of time."""
        core, steps, cells = self._net._core, [], []
        for p, shift in self._landings:
            counts = np.diff(core.spikes_until(p.number).astype(np.int64))
            steps.append(np.repeat(np.arange(1, len(counts) + 1), counts))
            cells.append(core.spikes(p.number).astype(np.int64) + shift)
        steps, cells = np.concatenate(steps), np.concatenate(cells)
        order = np.lexsort((cells, steps))
        return np.round(steps[order] * self._net.h, 9), cells[order]

    @property
    def spiked(self):
        """Which cells spiked in the last step."""
        out = np.zeros(self.cells, bool)
        times, cells = self.spikes
        out[cells[times == self._net.time]] = self._net._core.now > 0
        return out

    def rate(self, window=10):
        """Spikes per second per cell, as (window start times in ms, rates)."""
        width = max(1, self._net._steps(window))
        steps = np.rint(self.spikes[0] / self._net.h).astype(int) - 1
        counts = np.bincount(steps // width, minlength=math.ceil(self._net._core.now / width))
        lengths = np.minimum(width, self._net._core.now - np.arange(len(counts)) * width)
        return np.arange(len(counts)) * width * self._net.h, counts / (lengths * self._net.h / 1000 * self.cells)

    def set(self, cells=None, **values):
        """Change voltages or settings now, for all cells or the ones in `cells`."""
        core = self._net._core
        chosen = np.arange(self.cells) if cells is None else np.atleast_1d(np.asarray(cells, int))
        if chosen.size and (chosen.min() < 0 or chosen.max() >= self.cells):
            raise IndexError(f"{self.path} has cells 0 to {self.cells - 1}.")
        full = {}
        for name, value in values.items():
            value = np.broadcast_to(np.asarray(value, float), chosen.shape)
            for p in self._members:
                self._get(p, name)      # says so if there is no such thing
                bounds = p.bounds.get(name) or F.DENDRITE.fields.get(name) or F.VALUE
                check_values(name, bounds.other if isinstance(bounds, F.Or) else bounds, value)
            full[name] = value
        before = [(p, dict(p.settings), dict(p.dendrite), core.values(p.number)) for p in self._members]
        try:
            for p, shift in self._landings:
                mine = (chosen >= shift) & (chosen < shift + p.cells)
                if not mine.any():
                    continue
                rows = core.values(p.number)
                for name, value in full.items():
                    if name in p.variables:
                        rows[p.variables.index(name), chosen[mine] - shift] = value[mine]
                        continue
                    where = p.settings if name in p.settings else p.dendrite
                    new = where[name]
                    new = np.full(p.cells, np.nan) if new is None else new.copy()
                    new[chosen[mine] - shift] = value[mine]
                    if np.isnan(new).any():
                        raise ValueError("coupling was worked out for each cell, so set it for all of them.")
                    where[name] = new
                self._send(p)
                core.set_values(p.number, rows)
        except ValueError:
            self._restore(before, voltages=True)
            raise
        self._net._log(self.path, cells, values, lambda: self._restore(before))

    def _send(self, p):
        if p.python:
            p.python.use(p.settings)
        try:
            self._net._core.settings(p.number, list(p.settings.values()),
                                     dendrite_rows(p.dendrite, p.parts) if p.parts > 1 else [])
        except ValueError as error:
            raise self._net._plan.solver_problem(p, p.solver, error) from None

    def _restore(self, before, voltages=False):
        for p, settings, dendrite, rows in before:
            p.settings, p.dendrite = settings, dendrite
            self._send(p)
            if voltages:
                self._net._core.set_values(p.number, rows)


class WireView:
    """One wire. Synapses are in order of source cell, then target cell."""

    def __init__(self, net, path):
        self._net, self.path = net, path
        self._wire = net._plan.wires[path]
        self._device = self._wire.number < 0

    def __repr__(self):
        return f"<{self.path}: {self._wire.source} to {self._wire.target}, {len(self.weight)} synapses>"

    def _read(self):
        start, target, weight, delay = self._net._core.wire(self._wire.number)
        source = np.repeat(np.arange(len(start) - 1), np.diff(start.astype(np.int64)))
        order = np.lexsort((target, source))
        return source, target.astype(np.int64), weight, delay, order

    @property
    def pairs(self):
        """Source and target of each synapse, one row each. Cells count from 0."""
        if self._device:
            return np.array([(0, i) for i in range(len(self.weight))]).reshape(-1, 2)
        source, target, _, _, order = self._read()
        return np.column_stack([source[order], target[order]])

    @property
    def weight(self):
        """In pA, always positive."""
        if self._device:
            return np.concatenate([self._net._core.input(i)[1] for i, _, _ in self._wire.inputs])
        _, _, weight, _, order = self._read()
        return weight[order]

    @property
    def delay(self):
        """In ms, in whole steps."""
        if self._device:
            raise AttributeError("The delay of a device's wire moves its start, and cannot be read back.")
        _, _, _, delay, order = self._read()
        return delay[order] * self._net.h

    def set(self, cells=None, **values):
        """Change weight or delay for all synapses, or the ones in `cells`, by their place in `pairs`."""
        unknown = set(values) - {"weight", "delay"}
        if unknown:
            raise AttributeError(f'Only weight and delay of a wire can change while running, not '
                                 f'"{sorted(unknown)[0]}".')
        if self._device and "delay" in values:
            raise AttributeError("The delay of a device's wire cannot change while running.")
        old = {name: getattr(self, name) for name in values}
        for name, value in values.items():
            check_values(name, F.NOT_NEGATIVE if name == "weight" else F.VALUE, value)
        new = {}
        for name, value in values.items():
            new[name] = old[name].copy()
            new[name][slice(None) if cells is None else cells] = value
        core, number = self._net._core, self._wire.number
        if self._device:
            undo = lambda: self._write(old)
        else:                           # keep the order too, for pairs that are there twice
            _, *before = core.wire(number)
            undo = lambda: core.restore_wire(number, *before)
        self._write(new)
        self._net._log(self.path, cells, values, undo)

    def _write(self, new):
        core = self._net._core
        if self._device:
            first = 0
            for i, p, _ in self._wire.inputs:
                size = core.input(i)[0]
                core.set_input(i, self._net._plan.spike_keys(self.path, size), size,
                               new["weight"][first:first + p.cells])
                first += p.cells
            return
        order = self._read()[4]
        weight = delay = None
        if "weight" in new:
            weight = np.empty_like(new["weight"])
            weight[order] = new["weight"]
        if "delay" in new:
            delay = np.empty(len(order), np.uint32)
            delay[order] = np.maximum(1, np.floor(new["delay"] / self._net.h + 0.5)).astype(np.uint32)
        core.set_wire(self._wire.number, weight, delay)


class DeviceView:
    """Background, a stimulator, a recorder or a probe."""

    def __init__(self, net, path):
        self._net, self.path = net, path
        self._device = net._plan.devices[path]
        self.kind = self._device["kind"]

    def __repr__(self):
        return f"<{self.path}: {self.kind}>"

    def _need(self, *kinds):
        if self.kind not in kinds:
            raise AttributeError(f"{self.path} is a {self.kind}, which has none.")

    @property
    def spikes(self):
        """What a recorder saw, as {population: (times in ms, cells)}."""
        self._need("recorder")
        return {path: self._net[path].spikes for path in self._device["on"]}

    def rate(self, window=10):
        """Spikes per second per cell, as {population: (window start times, rates)}."""
        self._need("recorder")
        return {path: self._net[path].rate(window) for path in self._device["on"]}

    @property
    def v(self):
        """What a probe saw, as steps by parts in mV, with the soma first."""
        self._need("probe")
        number, p = self._net._plan.probes[self.path]
        return self._net._core.probe(number).reshape(-1, p.parts)

    @property
    def times(self):
        self._need("probe")
        return np.round(np.arange(1, self._net._core.now + 1) * self._net.h, 9)

    def set(self, cells=None, **values):
        """Change `rate` of background, or `size` of a stimulator, for every target cell."""
        self._need("background", "stimulator")
        name = "rate" if self.kind == "background" else "size"
        if set(values) != {name} or cells is not None or np.ndim(values[name]):
            raise AttributeError(f'Give one number, as set({name}=...).')
        counts_spikes = self.kind == "background" or self._device["pattern"] == "spikes"
        check_values(name, F.NOT_NEGATIVE if counts_spikes else F.VALUE, values[name])
        core, plan, old = self._net._core, self._net._plan, []
        for wire in plan.wires.values():
            if wire.source != self.path:
                continue
            for i, p, times in wire.inputs:
                size, weight, _, _ = core.input(i)
                old.append((wire.path, i, size))
                scale = times * self._net.h / 1000 if times else 1
                self._write(wire.path, i, np.full(p.cells, values[name] * scale), weight)

        def undo():
            for path, i, size in old:
                self._write(path, i, size, core.input(i)[1])
        self._net._log(self.path, None, values, undo)

    def _write(self, path, i, size, weight):
        self._net._core.set_input(i, self._net._plan.spike_keys(path, size), size, weight)
