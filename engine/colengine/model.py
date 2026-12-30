"""Neuron models written in Python.

A model is a small class. Every method works on a whole population at once, so its
arguments are NumPy arrays with one value for each cell:

    class Quadratic:
        settings = {"C": 100, "k": 0.7, "rest": -60, "threshold": -40, "peak": 35, "reset": -50}
        resting = "rest"

        def slope(self, v, current, s):
            return (s.k * (v - s.rest) * (v - s.threshold) + current) / s.C

        def spikes(self, v, s):
            return v >= s.peak

        def after_spike(self, v, s):
            return s.reset

More variables are named in `variables`, with where they start, as a number or a
function of (v, s). They then follow v in every call, and `slope` and `after_spike` give
back one value for each. A setting called `refractory` holds the voltage still for that
many ms after a spike. A setting called `threshold` or `v_threshold` is the one that an adaptive
threshold raises. A `slope_change` method lets the `implicit` solver use the model. It gives a list
for each variable: its slope against every variable, then the current.
A setting can also be {"default": 100, "above": 0}, with `low`, `high` or `above` as bounds.
"""

from types import SimpleNamespace

import numpy as np

from colfile.fields import Number


class PythonModel:
    """Wraps a user's class for the C++ engine."""

    def __init__(self, model):
        self.model = model() if isinstance(model, type) else model
        self.bounds, self.defaults = {}, {}
        for name, value in self.model.settings.items():
            limits = dict(value) if isinstance(value, dict) else {"default": value}
            self.defaults[name] = limits.pop("default")
            limits.pop("unit", None)
            self.bounds[name] = Number(spread=True, **limits)
        self.variables = dict(getattr(self.model, "variables", {}))
        self.resting = self.model.resting
        self.s = SimpleNamespace()

    def use(self, settings):
        self.s = SimpleNamespace(**settings)

    def _set_threshold(self, now):
        """The adaptive threshold moved, so methods see another threshold than the one that was set."""
        setattr(self.s, "threshold" if "threshold" in self.defaults else "v_threshold", now)

    def _rows(self, parts, n):
        parts = parts if isinstance(parts, (tuple, list)) else (parts,)
        if len(parts) != 1 + len(self.variables):
            raise ValueError(f"{type(self.model).__name__} must give {1 + len(self.variables)} "
                             f"values here, not {len(parts)}")
        return np.stack([np.broadcast_to(np.asarray(part, float), n) for part in parts])

    def _begin(self, y):
        out = np.array(y)
        for row, start in enumerate(self.variables.values(), 1):
            out[row] = start(y[0], self.s) if callable(start) else start
        return out

    def _slope(self, y, current):
        return self._rows(self.model.slope(*y, current[0], self.s), y.shape[1])

    def _spikes(self, y):
        return np.asarray(self.model.spikes(*y, self.s), bool)

    def _after_spike(self, y, spiked):
        return np.where(spiked, self._rows(self.model.after_spike(*y, self.s), y.shape[1]), y)

    def _slope_change(self, y, current):
        rows = self.model.slope_change(*y, current[0], self.s)
        rows = rows if len(self.variables) else [rows]
        return np.stack([np.broadcast_to(np.asarray(x, float), y.shape[1]) for row in rows for x in row])
