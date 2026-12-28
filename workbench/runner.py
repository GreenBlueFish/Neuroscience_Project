"""Runs the engine beside the window, so the window never waits. No window code.

One thread owns the engine. The window puts jobs in a queue, and picks up new spikes whenever it
draws. Jobs are done between two steps.
"""

import copy
import importlib.util
import inspect
import threading
import time
import traceback
from collections import deque
from pathlib import Path

import numpy as np

QUICK = 1.0             # seconds. A network that was built faster than this restarts by itself
TIDY_EVERY = 1000       # steps, as in colengine/engine.py
LEAST_KEPT = 10         # ms of spikes the engine always keeps, so that none is dropped before it was seen
LONGEST = 0.015         # seconds of stepping before looking at the queue again

NO_ENGINE = ("Running needs the engine, version 0.2.0 or newer. Publish or install it as engine/README.md says, "
             "then start the app again.")


class Cancelled(Exception):
    pass


def find_engine():
    """The engine's class, or None when it is missing or too old."""
    try:
        from colengine import Engine
    except ImportError:
        return None
    return Engine if hasattr(Engine, "update") else None


def load_models(folder):
    """The neuron models in the folder the user chose, as {class name: class}. This runs their code."""
    found = {}
    for path in sorted(Path(folder).glob("*.py")) if folder else ():
        spec = importlib.util.spec_from_file_location(f"column_models.{path.stem}", path)
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except Exception as error:
            line = traceback.extract_tb(error.__traceback__)[-1].lineno
            raise ValueError(f"{path.name} in your Models folder has a mistake near line {line}: {error}") from None
        for name, thing in vars(module).items():
            if inspect.isclass(thing) and thing.__module__ == module.__name__ and hasattr(thing, "slope") \
                    and hasattr(thing, "after_spike"):
                found[name] = thing
    return found


def wanted_models(flat):
    names = {p["model"]["name"] for p in flat["populations"]}
    return {name.removeprefix("plugin:") for name in names if name.startswith("plugin:")}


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
        self._pulses = []                       # (step, path, cells) that are still to come
        self._new = []
        self._jobs, self._bell = deque(), threading.Condition()
        self._stop = self._closed = False
        self._begin = self._passed = self._chunk = 0
        self._marks = deque()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="runner")
        self._thread.start()

    # -- called by the window ------------------------------------------------------

    def play(self, flat):
        self._do(self._play, flat)

    def pause(self):
        self._stop = True                       # also takes back a build that is still going
        self._do(self._pause)

    def step(self, flat, ms=0):
        """Forward by this many ms, or by one step."""
        self._do(self._some, flat, ms)

    def start_over(self, flat):
        self._do(self._restart, flat)

    def change(self, flat):
        self._do(self._change, flat)

    def pulse(self, flat, path, spikes, every, share):
        self._do(self._pulse, flat, path, spikes, every, share)

    def set_speed(self, slower):
        self._do(self._set_speed, slower)

    def set_saving(self, every, keep, spikes):
        """All in ms. No `every` turns saving off, and no `spikes` keeps them all."""
        spikes = None if spikes is None else max(spikes, LEAST_KEPT)
        self._do(self._set_saving, (every, keep, spikes))

    def take(self):
        """What is new since the last call: (run, time, spikes by group, network), all of one moment.

        The network is None when there is none yet.
        """
        with self._bell:
            new, self._new = self._new, []
            run, now, flat = self.run, self.time, self.shown
        spikes = {}
        for some in new:
            for group, pair in some.items():
                spikes.setdefault(group, []).append(pair)
        return run, now, {group: tuple(np.concatenate(x) for x in zip(*pairs)) for group, pairs in spikes.items()}, \
            flat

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
                self.building = False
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
        for step, path, cells in [p for p in self._pulses if p[0] <= now]:
            self.net[path].fire(cells)
        self._pulses = [p for p in self._pulses if p[0] > now]
        steps = min([steps, *(p[0] - now for p in self._pulses)])
        if self.saving[2] is not None:          # stop just before the engine drops old spikes, to pick them up
            left = -(now + 1) % TIDY_EVERY
            steps = min(steps, left or 1)
        self.net.step(steps)
        self._publish()
        return steps

    def _publish(self):
        net = self.net
        new = {g: pair for g, pair in net.recent(self.time).items() if len(pair[0])}
        with self._bell:
            self._new.append(new)
            self.time, self.kept_from = net.time, net.kept_from

    # -- the jobs ----------------------------------------------------------------------

    def _forget(self):
        """Leave no network, so the next Run builds one."""
        self.net = self.made_from = None
        self.playing = self.building = False
        self._begin_run()

    def _begin_run(self):
        with self._bell:
            self.run += 1
            self._new, self.time, self.kept_from = [], 0.0, 0.0
            self.shown = self.flat if self.net else None
        self._pulses = []

    def _need(self, flat):
        if self.net is None:
            self._build(flat)
        elif flat != self.flat:
            self._change(flat)
            if self.net is None:
                self._build(flat)

    def _build(self, flat):
        engine = find_engine()
        if engine is None:
            raise RuntimeError(NO_ENGINE)
        self.error, self.net, self._stop = "", None, False
        self.progress, self.building = (0, len(flat["wires"])), True
        models = {}
        if wanted_models(flat):
            models = load_models(self.models())
            missing = sorted(wanted_models(flat) - set(models))
            if missing:
                raise ValueError(f'The neuron model "{missing[0]}" is not in your Models folder. '
                                 "Choose the folder under More, Models folder.")

        def progress(done, count):
            self.progress = done, count
            if self._stop:
                raise Cancelled
        begin = time.perf_counter()
        every, keep, spikes = self.saving
        net = engine(flat, models=models, save_every=every, keep=keep, keep_spikes=spikes, progress=progress)
        if self._stop:
            raise Cancelled
        self.took = time.perf_counter() - begin
        self.net, self.flat, self.made_from, self.h = net, flat, copy.deepcopy(flat), net.h
        self._chunk = 1
        self.building = False
        self._begin_run()

    def _play(self, flat):
        self._need(flat)
        self.error, self.playing, self._stop = "", True, False
        self._pace()

    def _pace(self):
        self._begin, self._passed, self.speed = time.perf_counter(), 0, None
        self._marks.clear()

    def _pause(self):
        self.playing, self._stop = False, False
        self.speed = None

    def _some(self, flat, ms):
        self._pause()
        self._need(flat)
        self.error, left = "", max(1, round(ms / self.h))
        while left and not self._stop:
            left -= self._run(min(left, 100))

    def _restart(self, flat):
        self._pause()
        self.error = self.notice = ""
        if self.net is None:
            return self._begin_run()
        if self._starts_differently(flat):
            return self._forget()
        if self.net.time:
            self.net.back(self.net.time)
        self._begin_run()
        if self.net.update(flat):
            return self._forget()
        self.flat = flat

    def _starts_differently(self, flat):
        """Neuron settings can change where a run starts, so for those a new network is needed."""
        return self.made_from["populations"] != flat["populations"]

    def _change(self, flat):
        if self.net is None or flat == self.flat:
            return
        was = self.playing
        reason = "the neuron settings" if not self.net.time and self._starts_differently(flat) else \
            self.net.update(flat)
        if not reason:
            self.flat = flat
            return
        quick = self.took < QUICK
        self._forget()
        self.notice = reason
        if was and quick:
            self._play(flat)

    def _pulse(self, flat, path, spikes, every, share):
        self._need(flat)
        self.error = ""
        count = self.net[path].cells
        now = max(1, round(self.net.time / self.h))     # never at 0 ms, so that starting over drops it
        some = round(count * share / 100)
        cells = None if some >= count else \
            np.sort(np.random.default_rng([flat["run"]["seed"], now]).choice(count, some, replace=False))
        gap = max(1, round(every / self.h))
        self._pulses += [(now + i * gap, path, cells) for i in range(spikes)] if some else []

    def _set_speed(self, slower):
        self.slower = slower
        self._pace()

    def _set_saving(self, saving):
        if saving != self.saving:
            self.saving = saving
            if self.net:
                self.net.saving(*saving)
