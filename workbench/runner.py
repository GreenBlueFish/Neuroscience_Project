"""Runs the engine beside the window, so the window never waits. No window code.

One thread owns the engine. The window puts jobs in a queue, and picks up new spikes whenever it
draws. Jobs are done between two steps.
"""

import copy
import hashlib
import importlib.util
import inspect
import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .weights import SAMPLE_EVERY, BINS, Weights, firing_of, largest, learning_wires, pieces

QUICK = 1.0             # seconds. A network that was built faster than this restarts by itself
TIDY_EVERY = 1000       # steps, as in colengine/engine.py
LEAST_KEPT = 10         # ms of spikes the engine always keeps, so that none is dropped before it was seen
LONGEST = 0.015         # seconds of stepping before looking at the queue again

NO_ENGINE = ("Running needs the engine, version 0.3.0 or newer. Publish or install it as engine/README.md says, "
             "then start the app again.")


class Cancelled(Exception):
    pass


@dataclass
class Event:
    """One thing that was done to a running network. It happens before the step after `step`."""
    step: int
    kind: str                   # pulse, change, cell or learning
    data: tuple = ()            # (group, spikes, every, share), or (group, cell, values), or (on,)
    flat: object = None         # for a change: the network from then on
    chip: object = None         # and its drawing
    repeated: bool = False      # done by repeating an earlier run


@dataclass
class Log:
    """A run: the drawing it began with, and everything done to it since."""
    flat: object
    chip: object
    h: float
    events: list = field(default_factory=list)
    weights: tuple = ()         # the saved weights it began with, as (file, a sign of what is in it), or nothing
    exact: bool = True          # False when it went on from the past after learning, so it cannot be repeated

    def flat_at(self, step):
        return next((e.flat for e in reversed(self.events) if e.kind == "change" and e.step <= step), self.flat)


def find_engine():
    """The engine's class, or None when it is missing or too old."""
    try:
        from colengine import Engine
    except ImportError:
        return None
    return Engine if hasattr(Engine, "restart") else None


def sign_of(file):
    """Different whenever the saved weights are."""
    try:
        return hashlib.sha256(Path(file).read_bytes()).hexdigest()[:16]
    except OSError:
        return ""


def load_yours(folder):
    """The neuron models and the learning rules in the folder the user chose, each as {class name: class}.

    This runs their code.
    """
    models, rules = {}, {}
    for path in sorted(Path(folder).glob("*.py")) if folder else ():
        spec = importlib.util.spec_from_file_location(f"column_models.{path.stem}", path)
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except Exception as error:
            line = traceback.extract_tb(error.__traceback__)[-1].lineno
            raise ValueError(f"{path.name} in your Models folder has a mistake near line {line}: {error}") from None
        for name, thing in vars(module).items():
            if not inspect.isclass(thing) or thing.__module__ != module.__name__:
                continue
            if hasattr(thing, "slope") and hasattr(thing, "after_spike"):
                models[name] = thing
            elif hasattr(thing, "settings") and (hasattr(thing, "arrives") or hasattr(thing, "fires")):
                rules[name] = thing
    return models, rules


def wanted(flat):
    """The names of the user's own (neuron models, learning rules) that a network needs."""
    models = {p["model"]["name"] for p in flat["populations"]}
    rules = {w["learning"]["rule"] for w in learning_wires(flat).values()}
    return tuple({name.removeprefix("plugin:") for name in names if name.startswith("plugin:")}
                 for names in (models, rules))


class Runner:
    def __init__(self, models=lambda: ""):
        self.models = models                    # gives the folder with the user's own neuron models
        self.net = self.flat = self.made_from = self.shown = None
        self.playing = self.building = False
        self.slower = 100.0                     # 0 is as fast as possible
        self.saving = (10, 1000, None)
        self.time, self.h = 0.0, 0.1
        self.kept_from = 0.0
        self.progress = (0, 0)
        self.speed = None                       # how much slower than life it really is, while playing
        self.error = ""                         # why it stopped
        self.notice = ""                        # what made it start over
        self.run = 0                            # goes up each time a run starts at 0 ms
        self.took = 0.0                         # seconds of the last build
        self.log = None                         # what was done in this run, for repeating it
        self.version = 0                        # goes up whenever the log is different
        self.traces = {}                        # probe -> (the time before its first row, rows of voltages)
        self.watched = None                     # (group, cell) whose values are wanted
        self.cell_now = None                    # and those values, as (group, cell, time, voltages, settings)
        self.found = None                       # ((group, cell, incoming), what it connects to)
        self.rewinding = False
        self.learning = True                    # the Learning switch
        self.start_from = None                  # a file with saved weights, or None for the starting ones
        self.learned = False                    # weights have changed since the start
        self.unsaved = False                    # and were not saved since
        self.earliest = 0.0                     # how far back the run can go on from, besides the start
        self.said = ""                          # something the user should know
        self.weights = Weights()                # of the wires that are watched over time
        self.firing = {}                        # learning wire -> how often the cells it goes to fire
        self.looked_at = None                   # the wire of the drawing whose weights are wanted now
        self.wire_now = None                    # and those: (wire, time, mean and quarters, counts, top)
        self._pulses = []                       # (step, path, cells) that are still to come
        self._script = deque()                  # events of an earlier run that are still to be repeated
        self._new, self._cut = [], None
        self._look_at = 0.0                     # when to fetch voltages again
        self._jobs, self._bell = deque(), threading.Condition()
        self._stop = self._closed = False
        self._begin = self._passed = self._chunk = 0
        self._marks = deque()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="runner")
        self._thread.start()

    # -- called by the window ------------------------------------------------------

    # `flat` is the network as the engine wants it, and `chip` the drawing it was made from.

    def play(self, flat, chip=None):
        self._do(self._play, flat, chip)

    def pause(self):
        self._stop = True                       # also takes back a build that is still going
        self._do(self._pause)

    def step(self, flat, ms=0, chip=None):
        """Forward by this many ms, or by one step."""
        self._do(self._some, flat, chip, ms)

    def start_over(self, flat, chip=None, weights=None):
        """Back to 0 ms, with the starting weights or with those in a file."""
        self._do(self._from_start, flat, chip, weights)

    def set_learning(self, on):
        """The Learning switch. While it is off, no weight changes."""
        self._do(self._by_hand, self._set_learning, on)

    def save_weights(self, file):
        self._do(self._save_weights, file)

    def watch_weights(self, wires):
        """Note the weights of these wires every so many ms of the run."""
        self._do(self._watch_weights, list(wires))

    def look_at_wire(self, wire=None):
        """Keep `wire_now` up to date with this wire of the drawing, or with none."""
        self._do(self._look_at_wire, wire)

    def change(self, flat, chip=None):
        self._do(self._by_hand, self._change, flat, chip)

    def pulse(self, flat, path, spikes, every, share, chip=None):
        self._do(self._by_hand, self._send, flat, chip, path, spikes, every, share)

    def set_cell(self, path, cell, values):
        """Give one cell other values, in the running network only."""
        self._do(self._by_hand, self._set_cell, path, cell, values)

    def back(self, ms, flat, chip=None):
        """Return to an earlier moment, and carry on from there with the values of `flat`."""
        self._do(self._by_hand, self._back, ms, flat, chip)

    def repeat(self, flat, chip, events, play=True, weights=None):
        """Start over from this network, and do the same things at the same times."""
        self._do(self._repeat, flat, chip, events, play, weights)

    def forget(self):
        """Drop the network and its list, because the whole drawing was replaced."""
        self._stop = True
        self._do(self._drop)

    def partners(self, flat, path, cell, incoming, chip=None):
        """Find what a cell connects to. The answer comes in `found`."""
        self._do(self._partners, flat, chip, path, cell, incoming)

    def watch_cell(self, path=None, cell=0):
        """Keep `cell_now` up to date with this cell, or with none."""
        self._do(self._watch_cell, path and (path, cell))

    def set_speed(self, slower):
        self._do(self._set_speed, slower)

    def set_saving(self, every, keep, spikes):
        """All in ms. No `every` turns saving off, and no `spikes` keeps them all."""
        spikes = None if spikes is None else max(spikes, LEAST_KEPT)
        self._do(self._set_saving, (every, keep, spikes))

    def take(self):
        """What is new since the last call: (run, time, spikes by group, network, cut), all of one moment.

        The network is None when there is none yet. `cut` is the moment the run went back to, or
        None. Spikes after it are no longer part of the run, except for the new ones given here.
        """
        with self._bell:
            new, self._new = self._new, []
            run, now, flat = self.run, self.time, self.shown
            cut, self._cut = self._cut, None
        spikes = {}
        for some in new:
            for group, pair in some.items():
                spikes.setdefault(group, []).append(pair)
        return run, now, {group: tuple(np.concatenate(x) for x in zip(*pairs)) for group, pairs in spikes.items()}, \
            flat, cut

    def list_events(self):
        """(version, the log with a list of its own), or None in place of the log."""
        with self._bell:
            log = self.log
            return self.version, log and Log(log.flat, log.chip, log.h, list(log.events), log.weights, log.exact)

    def wait(self, seconds=60):
        """Until every job so far is done. For the tests, and before closing."""
        done = threading.Event()
        self._do(done.set)
        if not done.wait(seconds):
            raise TimeoutError("The runner is still busy.")

    def close(self):
        self._stop = self._closed = True
        with self._bell:
            self._jobs.clear()
            self._bell.notify()

    # -- the thread ------------------------------------------------------------------

    def _do(self, job, *args):
        with self._bell:
            self._jobs.append((job, args))
            self._bell.notify()

    def _loop(self):
        while not self._closed:
            with self._bell:
                if not self._jobs:
                    nap = self._nap()
                    if nap is None or nap > 0:
                        self._bell.wait(nap)
                job, args = self._jobs.popleft() if self._jobs else (self._advance, ())
            if self._closed:
                break
            try:
                job(*args)
            except Cancelled:
                self._forget()
            except Exception as error:
                self.playing = False
                self.error = str(error) or type(error).__name__
                if self.building or job is self._advance:
                    self._forget()
                self.building = self.rewinding = False
        self.net = None

    def _nap(self):
        """Seconds until the next step is due. None is until something happens."""
        if not self.playing:
            return None
        if not self.slower:
            return 0
        due = self._begin + (self._passed + 1) * self.h * self.slower / 1000
        return min(max(due - time.perf_counter(), 0), 0.05)

    def _advance(self):
        if not self.playing:
            return
        now = time.perf_counter()
        steps = self._chunk
        if self.slower:
            due = int((now - self._begin) * 1000 / self.slower / self.h) - self._passed
            if due <= 0:
                return
            if (due - steps) * self.h * self.slower / 1000 > 0.2:       # it cannot keep up, so do not chase
                self._begin = now - (self._passed + steps) * self.h * self.slower / 1000
            steps = min(steps, due)
        done = self._run(steps)
        took = time.perf_counter() - now
        self._passed += done
        if took > LONGEST and self._chunk > 1:
            self._chunk = max(1, self._chunk // 2)
        elif took < LONGEST / 3 and done == self._chunk:
            self._chunk *= 2
        self._marks.append((now + took, self.time))
        while len(self._marks) > 2 and self._marks[-1][0] - self._marks[0][0] > 1:
            self._marks.popleft()
        (a, before), (b, after) = self._marks[0], self._marks[-1]
        if b - a > 0.3 and after > before:
            self.speed = (b - a) * 1000 / (after - before)

    def _run(self, steps):
        """Some steps, but only up to the next pulse. Returns how many."""
        now = round(self.net.time / self.h)
        while self._script and self._script[0].step <= now:
            self._redo(self._script.popleft())
        for step, path, cells in [p for p in self._pulses if p[0] <= now]:
            self.net[path].fire(cells)
        self._pulses = [p for p in self._pulses if p[0] > now]
        steps = min([steps, *(p[0] - now for p in self._pulses), *(e.step - now for e in list(self._script)[:1])])
        if self.saving[2] is not None:          # stop just before the engine drops old spikes, to pick them up
            left = -(now + 1) % TIDY_EVERY
            steps = min(steps, left or 1)
        if self.weights.rows:
            every = max(1, round(SAMPLE_EVERY / self.h))
            steps = min(steps, every - now % every)
        self.net.step(steps)
        if self.weights.rows and (now + steps) % every == 0:
            self.weights.sample(self.net)
        self._publish()
        return steps

    def _publish(self):
        net = self.net
        new = {g: pair for g, pair in net.recent(self.time).items() if len(pair[0])}
        with self._bell:
            self._new.append(new)
            self.time, self.kept_from = net.time, net.kept_from
        self._note_learning()
        self.unsaved = self.unsaved or self.learned and self.learning
        for count in self.firing.values():
            count.add(new, net.time)
        self._look()

    def _note_learning(self):
        """What the window has to know about learning, after some steps or a jump."""
        self.learned, self.earliest = self.net.has_learned, self.net.earliest

    def _look(self, now=False):
        """Fetch probe voltages and the values of the watched cell, but never spend much time on it."""
        begin = time.perf_counter()
        if self.net is None or not now and begin < self._look_at:
            return
        traces = {}
        for d in self.flat["devices"]:
            if d["kind"] == "probe" and d["path"] in self.net._plan.probes:
                probe = self.net[d["path"]]
                rows = probe.v
                traces[d["path"]] = round(self.net.time - len(rows) * self.h, 9), rows
        self.traces = traces
        if self.watched:
            path, cell = self.watched
            try:
                group = self.net[path]
                p = group._members[0]
                self.cell_now = path, cell, self.net.time, group.parts_v[cell], \
                    {name: float(getattr(group, name)[cell]) for name in (*p.variables[1:], *p.settings)}
            except (KeyError, IndexError, ValueError):
                self.cell_now = None
        if self.looked_at:
            self.wire_now = self._weights_of(self.looked_at)
        self._look_at = begin + max(0.04, 12 * (time.perf_counter() - begin))

    def _weights_of(self, wire):
        learns = learning_wires(self.flat)
        paths = [p for p in pieces([w["path"] for w in self.flat["wires"]], wire) if p in learns]
        if not paths:
            return None
        spread, top = self.net.spread(paths), largest(learns[paths[0]])
        top = top or 1.25 * max(spread[2], 1e-9)
        return wire, self.net.time, spread, self.net.counts(paths, top, BINS), top

    # -- the jobs ----------------------------------------------------------------------

    def _forget(self):
        """Leave no network, so the next Run builds one."""
        self.net = self.made_from = None
        self.playing = self.building = False
        self._begin_run(None, None)

    def _drop(self):
        self._pause()
        self._forget()

    def _begin_run(self, flat, chip):
        with self._bell:
            self.run += 1
            self._new, self._cut, self.time, self.kept_from = [], None, 0.0, 0.0
            self.shown = flat if self.net else None
            self.log = Log(flat, chip, self.h) if self.net else None
            self.version += 1
        self._pulses, self.traces, self.cell_now, self.found = [], {}, None, None
        self.wire_now, self.learned, self.unsaved, self.earliest, self.firing = None, False, False, 0.0, {}
        self.weights.clear()
        if self.net:
            self._begin_learning()
        self._script.clear()
        self._look(now=True)

    def _begin_learning(self):
        """A run begins: saved weights if they are wanted, the switch as it was left, and new counts."""
        if self.start_from:
            try:
                self.net.restart(weights=self.start_from)
                self.log.weights = str(self.start_from), sign_of(self.start_from)
            except ValueError as error:
                self.said, self.start_from = f"{error} The starting weights are used instead.", None
        if not self.learning:
            self.net.learning = False
            self._note(Event(0, "learning", (False,)))
        self._count_again()
        self.weights.sample(self.net)

    def _count_again(self, changed=None):
        """Start counting how often cells fire, for every learning wire, or for those that are new or changed."""
        wires = {path: self.net._plan.wires[path] for path in learning_wires(self.flat)}
        old = self.firing if changed is not None else {}
        counts = {path: old[path] if path in old and path not in changed else firing_of(self.net, wire)
                  for path, wire in wires.items()}
        self.firing = {path: count for path, count in counts.items() if count}

    def _note(self, event):
        with self._bell:
            if event.kind == "change" and not event.step and not self.log.events:
                self.log.flat, self.log.chip = event.flat, event.chip       # the run has not begun yet
            else:
                self.log.events.append(event)
            self.version += 1

    def _by_hand(self, job, *args):
        """The user does something, so what was still to be repeated is dropped."""
        if job != self._change or self.net and args[0] != self.flat:
            self._script.clear()
        job(*args)

    def _need(self, flat, chip):
        if self.net is None:
            self._build(flat, chip)
        elif flat != self.flat:
            self._by_hand(self._change, flat, chip)
            if self.net is None:
                self._build(flat, chip)

    def _build(self, flat, chip):
        engine = find_engine()
        if engine is None:
            raise RuntimeError(NO_ENGINE)
        self.error, self.net, self._stop = "", None, False
        self.progress, self.building = (0, len(flat["wires"])), True
        needs = wanted(flat)
        yours = load_yours(self.models()) if any(needs) else ({}, {})
        for need, have, words in zip(needs, yours, ("neuron model", "learning rule")):
            missing = sorted(need - set(have))
            if missing:
                raise ValueError(f'The {words} "{missing[0]}" is not in your Models folder. '
                                 "Choose the folder under More, Models folder.")

        def progress(done, count):
            self.progress = done, count
            if self._stop:
                raise Cancelled
        begin = time.perf_counter()
        every, keep, spikes = self.saving
        net = engine(flat, models=yours[0], rules=yours[1], save_every=every, keep=keep, keep_spikes=spikes,
                     progress=progress)
        if self._stop:
            raise Cancelled
        self.took = time.perf_counter() - begin
        self.net, self.flat, self.made_from, self.h = net, flat, copy.deepcopy(flat), net.h
        self._chunk = 1
        self.building = False
        self._begin_run(flat, chip)

    def _play(self, flat, chip):
        self._need(flat, chip)
        self.error, self.playing, self._stop = "", True, False
        self._pace()

    def _pace(self):
        self._begin, self._passed, self.speed = time.perf_counter(), 0, None
        self._marks.clear()

    def _pause(self):
        self.playing, self._stop = False, False
        self.speed = None
        self._look(now=True)

    def _some(self, flat, chip, ms):
        self._pause()
        self._need(flat, chip)
        self.error, left = "", max(1, round(ms / self.h))
        while left and not self._stop:
            left -= self._run(min(left, 100))
        self._look(now=True)

    def _restart(self, flat, chip):
        self._pause()
        self.error = self.notice = ""
        if self.net is None or self._starts_differently(flat):
            return self._forget()
        self.net.learning = True                # before any edit, so that the switch is part of the new run
        if self.net.time or self.net.edits or self.net.has_learned:
            self.net.restart()
        if self.net.update(flat):
            return self._forget()
        self.flat = flat
        self._begin_run(flat, chip)

    def _starts_differently(self, flat):
        """Neuron settings can change where a run starts, so for those a new network is needed."""
        return self.made_from["populations"] != flat["populations"]

    def _change(self, flat, chip, repeated=False):
        if self.net is None or flat == self.flat:
            return
        was = self.playing
        reason = "the neuron settings" if not self.net.time and self._starts_differently(flat) else \
            self.net.update(flat)
        if not reason:
            old, self.flat = self.flat, flat
            self._count_again(self._started_again(old, flat))
            with self._bell:
                self.shown = flat
            self._note(Event(round(self.net.time / self.h), "change", (), flat, chip, repeated))
            return self._look(now=True)
        quick = self.took < QUICK
        self._forget()
        self.notice = reason
        if was and quick:
            self._play(flat, chip)

    @staticmethod
    def _started_again(old, new):
        """The wires whose weights began again, or whose cells now get other patterns."""
        weights = {w["path"]: w["weight"] for w in old["wires"]}
        plays = [[d for d in flat["devices"] if d["kind"] == "patterns"] for flat in (old, new)]
        return {w["path"] for w in new["wires"] if w["weight"] != weights.get(w["path"]) or plays[0] != plays[1]}

    def _from_start(self, flat, chip, weights):
        self.start_from = weights
        self._restart(flat, chip)
        if self.net is None and weights:        # it says at once whether they fit
            self._build(flat, chip)

    def _set_learning(self, on, repeated=False):
        self.learning = on
        if self.net:
            self.net.learning = on
            self._note(Event(round(self.net.time / self.h), "learning", (on,), repeated=repeated))

    def _save_weights(self, file):
        if self.net is None:
            return
        try:
            self.net.save_weights(file)
        except ValueError as error:             # nothing learns here
            self.said = str(error)
            return
        self.unsaved = False
        self.said = f"The weights of {self.net.time:,.1f} ms are saved in {Path(file).name}."

    def _watch_weights(self, wires):
        self.weights.watch(wires)
        if self.net:
            self.weights.sample(self.net)

    def _look_at_wire(self, wire):
        self.looked_at, self.wire_now = wire, None
        self._look(now=True)

    def _send(self, flat, chip, path, spikes, every, share):
        self._need(flat, chip)
        self.error = ""
        self._pulse(Event(round(self.net.time / self.h), "pulse", (path, spikes, every, share)))

    def _pulse(self, event):
        self.net[event.data[0]]                         # says so if there is no such group
        self._pulses += self._shots(event)
        self._note(event)

    def _shots(self, event):
        """The moments at which a pulse makes cells fire. The same pulse always gives the same ones."""
        path, spikes, every, share = event.data
        count, now = self.net[path].cells, max(1, event.step)       # never at 0 ms, so starting over drops it
        some = round(count * share / 100)
        cells = None if some >= count else \
            np.sort(np.random.default_rng([self.flat["run"]["seed"], now]).choice(count, some, replace=False))
        gap = max(1, round(every / self.h))
        return [(now + i * gap, path, cells) for i in range(spikes)] if some else []

    def _set_cell(self, path, cell, values, repeated=False):
        if self.net is None:
            return
        self.net[path].set(cells=[cell], **values)
        self._note(Event(round(self.net.time / self.h), "cell", (path, cell, values), repeated=repeated))
        self._look(now=True)

    def _back(self, ms, flat, chip):
        if self.net is None:
            return
        self._pause()
        now, step = round(self.net.time / self.h), max(0, round(ms / self.h))
        if step < now:
            if self.net.has_learned and 0 < step * self.h < self.net.earliest:
                self.said = (f"This network has learned, so it can only run on from {self.net.earliest:,.1f} ms or later. "
                             "It goes on from the present instead.")
                self._cut = self.time           # so that the window looks at the present again
                return
            self.rewinding = True
            self.net.back((now - step) * self.h)
            self.rewinding = False
            step = round(self.net.time / self.h)            # with learning, it lands on a saved moment
            self.weights.cut(self.net.time)
            for count in self.firing.values():
                count.cut(self.net.time)
            with self._bell:
                cut = self.net.time
                self._new = [{g: (t[t <= cut], c[t <= cut]) for g, (t, c) in some.items()} for some in self._new]
                self._cut = cut if self._cut is None else min(self._cut, cut)
                self.time, self.kept_from = cut, self.net.kept_from
                self.log.events = [e for e in self.log.events if e.step <= step]
                self.log.exact = self.log.exact and not self.net.has_learned
                self.version += 1
            self.flat = self.log.flat_at(step)
            fired = {(e["step"], e["path"]) for e in self.net.edits if e.get("fire")}
            self._pulses = [shot for e in self.log.events if e.kind == "pulse" for shot in self._shots(e)
                            if shot[0] >= step and shot[:2] not in fired]
        if flat != self.flat:
            self._change(flat, chip)
        if self.net:
            self._note_learning()
        self._look(now=True)

    def _repeat(self, flat, chip, events, play, weights):
        self.start_from, self.learning = weights, True
        self._restart(flat, chip)
        if self.net is None:
            self._build(flat, chip)
        self._script = deque(sorted(events, key=lambda e: e.step))
        if play:
            self._play(flat, chip)

    def _redo(self, event):
        if event.kind == "pulse":
            self._pulse(Event(event.step, "pulse", event.data, repeated=True))
        elif event.kind == "cell":
            self._set_cell(*event.data, repeated=True)
        elif event.kind == "learning":
            self._set_learning(*event.data, repeated=True)
        else:
            left = self._script
            self._change(event.flat, event.chip, repeated=True)
            if self.net is None:
                raise ValueError("This run cannot be repeated from here on, because something it needs has changed.")
            self._script = left

    @property
    def repeating(self):
        return bool(self._script)

    def _partners(self, flat, chip, path, cell, incoming):
        if self.net is None:
            self._build(flat, chip)
        try:                                    # looking never changes the network, even if this name is old
            self.found = (path, cell, incoming), self.net[path].partners(cell, incoming)
        except (KeyError, IndexError):
            self.found = (path, cell, incoming), []

    def _watch_cell(self, watched):
        self.watched = watched
        self.cell_now = None
        self._look(now=True)

    def _set_speed(self, slower):
        self.slower = slower
        self._pace()

    def _set_saving(self, saving):
        if saving != self.saving:
            self.saving = saving
            if self.net:
                self.net.saving(*saving)
