"""The class you use: step, run, look inside, change values and go back."""

import copy
import math
from difflib import get_close_matches

import numpy as np

from colfile import flatten
from colfile import fields as F

from .compare import compare
from .plan import Plan, dendrite_rows

TIDY_EVERY = 1000                       # steps between dropping old spikes


class Engine:
    """A running network.

    chip: a path to a .col.json file. To run edits that are not saved, give the path they
    belong to and pass the edited chip as `unsaved`. A flat network from colfile works too.
    models: neuron models written in Python, as {"name": Class}, for `plugin:name`.
    save_every, keep: how often a state is saved for going back, and for how long, in ms.
    With save_every=None nothing is saved, and going back replays from the start.
    keep_spikes: how many ms of spikes and probe voltages to keep. None keeps them all.
    progress: called as progress(wires made, wires in all) while building. If it raises, the
    building stops.
    """

    def __init__(self, chip, unsaved=None, models=None, save_every=10, keep=1000, keep_spikes=None,
                 progress=None):
        self._plan = Plan(read_flat(chip, unsaved), models or {}, progress)
        self._core = self._plan.core
        self.h = self._plan.h
        self.edits = []                 # every change made, oldest first
        self._undo = []
        self._states = {0: self._core.save()}
        self.saving(save_every, keep, keep_spikes)

    def saving(self, every, keep=1000, spikes=None):
        """Change how states are saved and how long spikes are kept, all in ms. It changes no spike."""
        self._save_every = max(1, self._steps(every)) if every else None
        if not every:
            self._states = {0: self._states[0]}
        self._keep = self._steps(keep)
        self._keep_spikes = None if spikes is None else max(0, self._steps(spikes))

    # -- time ------------------------------------------------------------------

    @property
    def time(self):
        """Time so far, in ms."""
        return round(self._core.now * self.h, 9)

    def _steps(self, ms):
        return math.floor(ms / self.h + 0.5)

    def step(self, steps=1):
        """Move forward by whole time steps."""
        core, end = self._core, self._core.now + steps
        while core.now < end:
            stops = [end] + [(core.now // every + 1) * every for every in
                             (self._save_every, TIDY_EVERY if self._keep_spikes is not None else None) if every]
            core.run(min(stops) - core.now)
            now, every = core.now, self._save_every
            if every and now % every == 0:
                self._states[now] = core.save()
                for step in [s for s in self._states if 0 < s <= now - self._keep - every]:
                    del self._states[step]
            if self._keep_spikes is not None and now % TIDY_EVERY == 0:
                core.forget(now - self._keep_spikes, min([step for step in self._states if step] or [now]))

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
            what = self[edit["path"]]
            if edit.get("fire"):
                what.fire(edit["cells"])
            elif edit.get("file"):
                what._change(edit["values"], edit.get("own"))
            else:
                what.set(cells=edit["cells"], **edit["values"])

    # -- following the file -------------------------------------------------------

    def update(self, chip, unsaved=None):
        """Take over what changed in the chip, as if the network had been built with it.

        Returns None when it did. When something needs a new network, it changes nothing and
        returns what that was, in words. Settings with a spread give each cell the value that a
        fresh network would. Probes and recorders come and go without touching the run.
        """
        jobs, probes, reason = compare(self._plan, read_flat(chip, unsaved))
        if reason:
            return reason
        done = len(self.edits)
        try:
            for path, values, own in jobs:
                self[path]._change(values, own)
        except ValueError as error:     # the numerical method cannot do it, but another one may
            while len(self.edits) > done:
                self.edits.pop()
                self._undo.pop()()
            return str(error)
        for old, new in probes:
            self._swap_listener(old, new)
        return None

    def _swap_listener(self, old, new):
        plan = self._plan
        if old:
            plan.devices.pop(old["path"])
            plan.flat["devices"].remove(plan.flat_of.pop(old["path"]))
            if old["path"] in plan.probes:
                self._core.remove_probe(plan.probes.pop(old["path"])[0])
        if new:
            plan.devices[new["path"]] = plan.flat_of[new["path"]] = new
            plan.flat["devices"].append(new)
            if new["kind"] == "probe":
                plan._add_probe(new)

    def add_probe(self, path, on, cell=0):
        """Listen to one more cell from now on. The run does not notice."""
        self._swap_listener(self._plan.devices.get(path),
                            {"path": path, "kind": "probe", "on": self[on].path, "cell": cell})
        return self[path]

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
        """Every spike that is kept, as {population: (times in ms, cells)}."""
        return self.recent(0)

    def recent(self, since):
        """The spikes after this moment in ms, as {population: (times in ms, cells)}."""
        return {group["path"]: self[group["path"]].recent(since) for group in self._plan.flat["groups"]}

    @property
    def kept_from(self):
        """Spikes up to this moment, in ms, have been dropped."""
        return round(self._core.kept_from * self.h, 9)

    def _log(self, path, cells, values, undo, **more):
        plain = {key: value.tolist() if isinstance(value, np.ndarray) else value
                 for key, value in values.items()}
        cells = None if cells is None else np.atleast_1d(cells).tolist()
        self.edits.append({"step": self._core.now, "path": path, "cells": cells, "values": plain} | more)
        self._undo.append(undo)


def read_flat(chip, unsaved=None):
    return copy.deepcopy(chip) if isinstance(chip, dict) else flatten(chip, unsaved)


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
        """Every spike that is kept, as (times in ms, cells), in order of time."""
        return self.recent(0)

    def recent(self, since):
        """The spikes after this moment in ms, as (times in ms, cells)."""
        steps, cells = self._since(self._net._steps(since))
        return np.round(steps * self._net.h, 9), cells

    def _since(self, step):
        found = [(self._net._core.spikes_since(p.number, step), shift) for p, shift in self._landings]
        if len(found) == 1:
            (steps, cells), shift = found[0]
            return steps, cells + shift
        steps = np.concatenate([steps for (steps, _), _ in found])
        cells = np.concatenate([cells + shift for (_, cells), shift in found])
        order = np.lexsort((cells, steps))
        return steps[order], cells[order]

    @property
    def spiked(self):
        """Which cells spiked in the last step."""
        out = np.zeros(self.cells, bool)
        out[self._since(self._net._core.now - 1)[1]] = True
        return out

    def rate(self, window=10):
        """Spikes per second per cell, as (window start times in ms, rates).

        Windows count from 0 ms. Ones whose spikes were dropped are left out.
        """
        net, width = self._net, max(1, self._net._steps(window))
        now, first = net._core.now, math.ceil(net._core.kept_from / width)
        counts = np.bincount((self._since(first * width)[0] - 1) // width - first,
                             minlength=max(0, math.ceil(now / width) - first))
        starts = (first + np.arange(len(counts))) * width
        lengths = np.minimum(width, now - starts)
        return starts * net.h, counts / (lengths * net.h / 1000 * self.cells)

    def partners(self, cell, incoming=False):
        """What one cell connects to, or with `incoming`, what connects to it.

        A list with one entry for each wire: its name, the population at the other end, and for
        every synapse the cell there, the weight in pA and the delay in ms.
        """
        plan, core = self._net._plan, self._net._core
        if not 0 <= cell < self.cells:
            raise IndexError(f"{self.path} has cells 0 to {self.cells - 1}.")
        place, out = plan.ends[self.path][0] + cell, []
        for wire in plan.wires.values():
            if wire.number < 0:
                continue
            here, there = (wire.target, wire.source) if incoming else (wire.source, wire.target)
            start, size = plan.ends[here]
            if not start <= place < start + size:
                continue
            cells, weight, delay = (core.incoming if incoming else core.outgoing)(wire.number, place - start)
            if len(cells):
                group = plan.members[there][0].group
                out.append({"wire": wire.path, "population": group,
                            "cells": cells.astype(np.int64) + plan.ends[there][0] - plan.ends[group][0],
                            "weight": weight, "delay": delay * self._net.h})
        return out

    def fire(self, cells=None):
        """Make cells fire in the next step, except those still resting after their last spike."""
        chosen = np.arange(self.cells) if cells is None else np.atleast_1d(np.asarray(cells, int))
        if chosen.size and (chosen.min() < 0 or chosen.max() >= self.cells):
            raise IndexError(f"{self.path} has cells 0 to {self.cells - 1}.")
        core = self._net._core
        for p, shift in self._landings:
            core.fire(p.number, chosen[(chosen >= shift) & (chosen < shift + p.cells)] - shift)
        self._net._log(self.path, cells, {}, lambda: [core.stop_fire(p.number) for p in self._members], fire=True)

    def _change(self, values, own=None):
        """Give settings new values from the file, drawn as a fresh network would."""
        [p] = self._members
        flat, before = self._net._plan.flat_of[p.path], (p, dict(p.settings), dict(p.dendrite), None)
        old = {key: copy.deepcopy(flat.get(key)) for key in ("model", "dendrite", "start_voltage")}
        old_own = list(flat.get("own_seeds", []))
        if own is not None:
            flat["own_seeds"][:] = own  # in place, because the drawing reads this list
        rest = p.python.resting if p.python else F.RESTING[p.model]
        linked = flat["start_voltage"] == old["model"].get(rest, "resting")
        for name, value in values.items():
            if name in p.settings:
                p.settings[name] = p.draw(name, value)
                flat["model"][name] = value
            else:
                p.dendrite[name] = p.settings[rest].copy() if value == "resting" else p.draw(name, value)
                flat["dendrite"][name] = value
        if rest in values:
            if linked:
                flat["start_voltage"] = "resting" if F.is_spread(values[rest]) else values[rest]
            if p.parts > 1 and flat["dendrite"]["rest"] == "resting":
                p.dendrite["rest"] = p.settings[rest].copy()

        def undo():
            for key, value in old.items():
                if value is not None:
                    flat[key] = value
            if own is not None:
                flat["own_seeds"][:] = old_own
            self._restore([before])
        try:
            self._send(p)
        except ValueError:
            undo()
            raise
        self._net._log(self.path, None, values, undo, file=True, **({} if own is None else {"own": list(own)}))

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
            changed, self._wire.changed = self._wire.changed, True

            def undo():
                core.restore_wire(number, *before)
                self._wire.changed = changed
        self._write(new)
        self._net._log(self.path, cells, values, undo)

    def _change(self, values, _=None):
        """Give the wire a new weight or delay from the file, drawn as a fresh network would."""
        core, plan, wire = self._net._core, self._net._plan, self._wire
        flat, number, changed = plan.flat_of[self.path], wire.number, wire.changed
        old = {name: flat[name] for name in values}
        if self._device:
            inputs = [(i, *core.input(i)[:2]) for i, _, _ in wire.inputs]

            def undo():
                flat.update(old)
                for i, size, weight in inputs:
                    core.set_input(i, plan.spike_keys(self.path, size), size, weight)
            flat.update(values)
            plan.resize_inputs(wire)
        else:
            before = core.wire(number)[1:] if changed else None

            def undo():
                flat.update(old)
                if before:
                    core.restore_wire(number, *before)
                else:                   # drawing them again is lighter than keeping them
                    plan.draw_wire(flat, number)
                wire.changed = changed
            flat.update(values)
            plan.draw_wire(flat, number)
            wire.changed = False
        self._net._log(self.path, None, values, undo, file=True)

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
        return self._net._core.probe(number)[1].reshape(-1, p.parts)

    @property
    def times(self):
        self._need("probe")
        start = self._net._core.probe(self._net._plan.probes[self.path][0])[0]
        return np.round(np.arange(start + 1, self._net._core.now + 1) * self._net.h, 9)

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

    def _change(self, values, _=None):
        """Give the device a new rate or size from the file, drawn as a fresh network would."""
        plan, core, flat = self._net._plan, self._net._core, self._device
        old = {name: flat[name] for name in values}
        wires = [wire for wire in plan.wires.values() if wire.source == self.path]
        inputs = [(wire.path, i, *core.input(i)[:2]) for wire in wires for i, _, _ in wire.inputs]

        def undo():
            flat.update(old)
            for path, i, size, weight in inputs:
                self._write(path, i, size, weight)
        flat.update(values)
        for wire in wires:
            plan.resize_inputs(wire)
        self._net._log(self.path, None, values, undo, file=True)

    def _write(self, path, i, size, weight):
        self._net._core.set_input(i, self._net._plan.spike_keys(path, size), size, weight)
