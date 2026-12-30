"""Learning rules written in Python.

A rule is a small class. Every method works on many connections at once, so its arguments are
NumPy arrays with one value for each connection:

    class Mine:
        settings = {"rate": 0.01, "w_max": 1000}

        def arrives(self, w, x, y, s):          # a spike reached these connections
            return w - s.rate * s.w_max * y

        def fires(self, w, x, y, s):            # the cells they go to fired
            return w + s.rate * s.w_max * x

`w` is the weight in pA. `x` says how recently the input arrived and `y` how recently the cell
fired: each goes up by 1 at a spike, after the rule was asked, and fades with the settings
`tau_plus` and `tau_minus`, or 20 ms. The engine keeps every weight between 0 and the setting
`w_max`, if there is one. Any method may be left out.

A rule can ask for more memories, with how fast each fades: a number in ms, the name of a setting,
or None for never. They then come last, as `m`, and the rule changes them in place:

    memories = {"note": "tau_note"}             # one for each connection
    cell_memories = {"limit": None}             # one for each receiving cell
    signals = ["reward"]                        # news it listens to, from net.signal("reward", 1)

    def arrives(self, w, x, y, s, m): ...
    def fires(self, w, x, y, s, m): ...
    def cell_fired(self, y, s, m): ...          # once for each cell, and the only place to change m.limit
    def signal(self, name, value, w, s, m): ... # for all connections at once. It gives back w
"""

from types import SimpleNamespace

import numpy as np

STDP = ("a_plus", "a_minus", "tau_plus", "tau_minus", "w_max", "spike_cost")
ASIDE = ("rule", "fires_least", "fires_most")       # in the file, but not for the rule itself


def names_of(rule, what):
    """The settings, memories or signals that a rule's class names."""
    return getattr(rule, what, None) or {}


class PythonRule:
    """Wraps a user's class for the C++ engine."""

    def __init__(self, rule, given):
        self.rule = rule() if isinstance(rule, type) else rule
        name = type(self.rule).__name__
        unknown = set(given) - set(self.rule.settings) - set(ASIDE)
        if unknown:
            raise ValueError(f'the learning rule {name} has no setting "{sorted(unknown)[0]}"')
        settings = dict(self.rule.settings) | {key: value for key, value in given.items() if key not in ASIDE}
        self.s = SimpleNamespace(**settings)
        self.notes, self.cell = (names_of(self.rule, what) for what in ("memories", "cell_memories"))
        self.signals = list(names_of(self.rule, "signals"))
        self.trace = [float(settings.get("tau_plus", 20)), float(settings.get("tau_minus", 20)),
                      float(settings.get("w_max", np.inf))]
        if min(self.trace[:2]) <= 0:
            raise ValueError(f"the learning rule {name} needs a tau_plus and tau_minus above 0")
        self.fades = [[self._time(tau, settings) for tau in kind.values()] for kind in (self.notes, self.cell)]

    @staticmethod
    def _time(tau, settings):
        return 0.0 if tau is None else float(settings[tau] if isinstance(tau, str) else tau)

    def _ask(self, method, w, x, y, notes, cell, *news):
        memory = SimpleNamespace(**dict(zip(self.notes, notes)), **dict(zip(self.cell, cell)))
        m = (memory,) if self.notes or self.cell else ()
        call = getattr(self.rule, method)
        if method == "cell_fired":
            call(y, self.s, *m)
            return None, [getattr(memory, name) for name in self.cell]
        w = call(*news, w, self.s, *m) if method == "signal" else call(w, x, y, self.s, *m)
        if w is None:
            raise ValueError(f"{method} of the learning rule {type(self.rule).__name__} must give back the weights")
        size = len(y)
        return (np.broadcast_to(np.asarray(w, float), size),
                [np.broadcast_to(np.asarray(getattr(memory, name), float), size) for name in self.notes])


def make_rule(learning, rules):
    """What the C++ engine needs for the `learning` of a wire: (rule, settings, traces, notes, cell, signals)."""
    name = learning["rule"]
    if name.startswith("plugin:"):
        name = name.removeprefix("plugin:")
        if name not in rules:
            raise ValueError(f'the learning rule "{name}" is not here. Pass it in, as '
                             f'Engine(..., rules={{"{name}": YourClass}})')
        made = PythonRule(rules[name], learning)
        return made, [], made.trace, *made.fades, made.signals
    if name == "reward_test":           # only the tests use it, so the file format does not know it
        return name, [learning[key] for key in ("rate", "w_max", "tau_note")], [20, 20, 0], [], [], ["reward"]
    return name, [float(learning.get(key, 0)) for key in STDP], [20, 20, 0], [], [], []
