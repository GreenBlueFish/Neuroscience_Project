"""The file format, written once as tables.

Checking, saving order and the JSON Schema all come from these tables, so a new
field is added in one place. The tables are at the bottom of this file.
"""

import re
import sys

from .errors import did_you_mean
from .spread import chance_in_range


class _Bad:
    """Stands in for a value that already has a problem, so it gets no second one."""

    def __repr__(self):
        return "BAD"


BAD = _Bad()
ID = re.compile(r"[A-Za-z0-9_.-]+")


def is_spread(value):
    return isinstance(value, dict) and "dist" in value


def _describe(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, dict):
        return "an object"
    if isinstance(value, list):
        return "a list"
    return f'the text "{value}"' if isinstance(value, str) else str(value)[:40]


# Each kind of field has `check`, which returns the value or BAD and reports problems
# to `log`, and `schema`, which gives its JSON Schema. `partial` is on for overrides,
# defaults and `sub`, where needed fields may be left out.

class Anything:
    what = "anything"

    def check(self, value, at, log, partial=False):
        return value

    def order(self, value):
        return value

    def wrong(self, value, at, log):
        log("E05", at, f"This must be {self.what}, not {_describe(value)}.")
        return BAD

    def schema(self):
        return {}


class Text(Anything):
    what = "text"

    def check(self, value, at, log, partial=False):
        return value if isinstance(value, str) else self.wrong(value, at, log)

    def schema(self):
        return {"type": "string"}


class Id(Text):
    def check(self, value, at, log, partial=False):
        if isinstance(value, str) and not ID.fullmatch(value):
            log("E06", at, f'"{value}" is not a valid id.',
                "Use English letters, digits, _ - and . only.")
            return value
        return super().check(value, at, log)

    def schema(self):
        return {"type": "string", "pattern": f"^{ID.pattern}$"}


class Flag(Anything):
    what = "true or false"

    def check(self, value, at, log, partial=False):
        return value if isinstance(value, bool) else self.wrong(value, at, log)

    def schema(self):
        return {"type": "boolean"}


class Choice(Anything):
    def __init__(self, *options):
        self.options = options
        self.what = "one of " + ", ".join(options)

    def check(self, value, at, log, partial=False):
        if not isinstance(value, str):
            return self.wrong(value, at, log)
        if value in self.options:
            return value
        log("E09", at, f'"{value}" is not known here.',
            did_you_mean(value, self.options) or f"Use {self.what}.")
        return BAD

    def schema(self):
        return {"enum": list(self.options)}


class Number(Anything):
    """A number. `above` leaves out the end itself, `low` and `high` include it."""

    def __init__(self, low=None, high=None, above=None, whole=False, spread=False):
        self.low, self.high, self.above = low, high, above
        self.whole, self.spread = whole, spread
        self.what = "a whole number" if whole else "a number"
        if spread:
            self.what += " or a spread"

    def check(self, value, at, log, partial=False):
        if self.spread and isinstance(value, dict):
            return self._check_spread(value, at, log)
        if isinstance(value, bool) or not isinstance(value, int if self.whole else (int, float)):
            return self.wrong(value, at, log)
        problem = None
        if self.low is not None and value < self.low:
            problem = f"at least {self.low}"
        elif self.above is not None and value <= self.above:
            problem = f"above {self.above}"
        elif self.high is not None and value > self.high:
            problem = f"at most {self.high}"
        elif not self.whole and not abs(value) <= sys.float_info.max:
            problem = "small enough for a computer to store"
        if problem:
            log("E10", at, f"{_describe(value)} is out of bounds. This must be {problem}.")
            return BAD
        return value

    def _check_spread(self, value, at, log):
        clean = SPREAD.check(value, at, log)
        source = clean.get("source", "user")
        if source is not BAD and source not in ("estimate", "user") and log.references is not None:
            if source not in log.references:
                log("E24", f"{at}/source", f'"{source}" is not in references.',
                    did_you_mean(source, log.references) or "Add the paper to references.")
        numbers = [clean.get(k) for k in ("mean", "variance", "min", "max")]
        if BAD not in numbers and None not in numbers[:2]:
            # The field's own bounds count too: a weight can never be below 0, for example.
            mean, variance, low, high = numbers
            low = max((v for v in (low, self.low, self.above) if v is not None), default=None)
            high = min((v for v in (high, self.high) if v is not None), default=None)
            if chance_in_range(mean, variance, low, high) < 1e-6 or variance == 0 and mean == self.above:
                log("E11", at, "Almost no draw could give an allowed value.",
                    "Widen the range or move the mean.")
        return clean

    def order(self, value):
        return SPREAD.order(value) if isinstance(value, dict) else value

    def schema(self):
        out = {"type": "integer" if self.whole else "number"}
        for key, limit in (("minimum", self.low), ("maximum", self.high),
                           ("exclusiveMinimum", self.above)):
            if limit is not None:
                out[key] = limit
        return {"anyOf": [out, SPREAD.schema()]} if self.spread else out


class Object(Anything):
    what = "an object"

    def __init__(self, fields, need=(), one_of=()):
        self.fields, self.need, self.one_of = fields, need, one_of

    def without(self, *names, **changes):
        fields = {k: v for k, v in self.fields.items() if k not in names}
        return Object(fields | changes)

    def check(self, value, at, log, partial=False):
        if not isinstance(value, dict):
            return self.wrong(value, at, log)
        clean = {}
        for key, item in value.items():
            where = f"{at}/{key}" if at else str(key)
            if key in self.fields:
                clean[key] = self.fields[key].check(item, where, log, partial)
                continue
            hint = did_you_mean(str(key), self.fields)
            log("E03", where, f'"{key}" is not a field here.', hint or "Remove it.")
            meant = hint.partition('"')[2].partition('"')[0]
            if meant and meant not in value:
                clean[meant] = BAD      # so the misspelled field is not also "missing"
        if not partial:
            for key in self.need:
                if key not in clean:
                    log("E04", f"{at}/{key}" if at else key, f'"{key}" is needed.')
                    clean[key] = BAD
        if self.one_of and sum(key in clean for key in self.one_of) != 1:
            log("E05" if clean else "E04", at, "Give exactly one of " + " or ".join(self.one_of) + ".")
            return BAD
        return clean

    def order(self, value):
        if not isinstance(value, dict):
            return value
        known = [k for k in self.fields if k in value]
        extra = [k for k in value if k not in self.fields]
        if "ext" in known:              # ext is always last
            known.remove("ext")
            extra.append("ext")
        return {k: self.fields[k].order(value[k]) if k in self.fields else value[k]
                for k in known + extra}

    def schema(self):
        out = {"type": "object", "additionalProperties": False,
               "properties": {k: v.schema() for k, v in self.fields.items()}}
        if self.need:
            out["required"] = list(self.need)
        if self.one_of:
            out["minProperties"] = out["maxProperties"] = 1
        return out


class Partial(Anything):
    """An object that only lists changes, so nothing in it is needed."""

    def __init__(self, inner):
        self.inner = inner

    def check(self, value, at, log, partial=True):
        return self.inner.check(value, at, log, True)

    def order(self, value):
        return self.inner.order(value)

    def schema(self):
        return _drop_required(self.inner.schema())


def _drop_required(schema):
    if isinstance(schema, dict):
        return {k: _drop_required(v) for k, v in schema.items() if k != "required"}
    return [_drop_required(v) for v in schema] if isinstance(schema, list) else schema


class Tagged(Anything):
    """An object whose other fields depend on one field, such as a device's `kind`."""

    what = "an object"

    def __init__(self, tag, kinds, plugins=False):
        self.tag, self.kinds, self.plugins = tag, kinds, plugins
        self.any_kind = Object({k: v for kind in kinds.values() for k, v in kind.fields.items()})
        self.choice = Choice(*kinds)

    def is_plugin(self, value):
        tag = value.get(self.tag)
        return self.plugins and isinstance(tag, str) and tag.startswith("plugin:")

    def check(self, value, at, log, partial=False):
        if not isinstance(value, dict):
            return self.wrong(value, at, log)
        if self.is_plugin(value):
            return value
        if self.tag not in value:
            if partial:
                return self.any_kind.check(value, at, log, True)
            log("E04", f"{at}/{self.tag}", f'"{self.tag}" is needed.')
            return BAD
        kind = self.choice.check(value[self.tag], f"{at}/{self.tag}", log)
        return BAD if kind is BAD else self.kinds[kind].check(value, at, log, partial)

    def order(self, value):
        if not isinstance(value, dict) or self.is_plugin(value):
            return value
        return self.any_kind.order(value)

    def schema(self):
        options = []
        for name, kind in self.kinds.items():
            option = kind.schema()
            option["properties"][self.tag] = {"const": name}
            option["required"] = sorted({self.tag, *option.get("required", [])})
            options.append(option)
        if self.plugins:
            options.append({"type": "object", "required": [self.tag],
                            "properties": {self.tag: {"type": "string", "pattern": "^plugin:"}}})
        return {"anyOf": options}


class Or(Anything):
    """One fixed word, or something else."""

    def __init__(self, word, other):
        self.word, self.other = word, other
        self.what = f'"{word}" or {other.what}'

    def check(self, value, at, log, partial=False):
        if value == self.word:
            return value
        if isinstance(value, str):
            return self.wrong(value, at, log)
        return self.other.check(value, at, log, partial)

    def order(self, value):
        return self.other.order(value)

    def schema(self):
        return {"anyOf": [{"const": self.word}, self.other.schema()]}


class List(Anything):
    what = "a list"

    def __init__(self, item, least=0):
        self.item, self.least = item, least

    def check(self, value, at, log, partial=False):
        if not isinstance(value, list):
            return self.wrong(value, at, log)
        if len(value) < self.least:
            log("E10", at, f"This list needs at least {self.least} entry.")
            return BAD
        used, clean = set(), []
        for i, item in enumerate(value):
            name = item.get("id") if isinstance(item, dict) else None
            if not isinstance(name, str) or not ID.fullmatch(name) or name in used:
                name = i                # no usable id, so say its place in the list
            used.add(name)
            clean.append(self.item.check(item, f"{at}/{name}", log))
        return clean

    def order(self, value):
        return [self.item.order(v) for v in value] if isinstance(value, list) else value

    def schema(self):
        out = {"type": "array", "items": self.item.schema()}
        return out | {"minItems": self.least} if self.least else out


class Map(Anything):
    what = "an object"

    def __init__(self, item):
        self.item = item

    def check(self, value, at, log, partial=False):
        if not isinstance(value, dict):
            return self.wrong(value, at, log)
        return {k: self.item.check(v, f"{at}/{k}", log) for k, v in value.items()}

    def order(self, value):
        return {k: self.item.order(v) for k, v in value.items()} if isinstance(value, dict) else value

    def schema(self):
        return {"type": "object", "additionalProperties": self.item.schema()}


# ---------------------------------------------------------------------------
# The tables. Fields are in the order they are saved.
# ---------------------------------------------------------------------------

TEXT, NAME, ANY = Text(), Id(), Anything()
COUNT, INDEX = Number(low=1, whole=True), Number(low=0, whole=True)
VALUE = Number(spread=True)                 # any number, or a spread
POSITIVE = Number(above=0, spread=True)
NOT_NEGATIVE = Number(low=0, spread=True)

SPREAD = Object({
    "dist": Choice("gaussian"), "mean": Number(), "variance": Number(low=0),
    "min": Number(), "max": Number(), "source": TEXT,
    "data": Object({"mean": Number(), "variance": Number(low=0)}, need=("mean", "variance")),
}, need=("dist", "mean", "variance"))

EXCITES = ("pyramidal", "stellate", "relay_first", "relay_higher")
INHIBITS = ("pv", "sst", "vip", "reticular", "inhibitory")

MODEL = Tagged("name", {
    "lif": Object({"name": TEXT, "C": POSITIVE, "tau_m": POSITIVE, "E_leak": VALUE,
                   "threshold": VALUE, "reset": VALUE, "refractory": NOT_NEGATIVE}),
    "izhikevich": Object({"name": TEXT, "C": POSITIVE, "k": VALUE, "v_rest": VALUE,
                          "v_threshold": VALUE, "a": VALUE, "b": VALUE, "c": VALUE, "d": VALUE,
                          "v_peak": VALUE}),
}, plugins=True)

DENDRITE = Object({
    "length": POSITIVE, "diameter": POSITIVE, "membrane_resistance": POSITIVE,
    "inner_resistance": POSITIVE, "membrane_capacitance": POSITIVE, "rest": VALUE,
    "coupling": Or("auto", NOT_NEGATIVE),
})

_population = Object({
    "id": NAME, "kind": Choice(*EXCITES, *INHIBITS), "layer": TEXT,
    "share": Number(above=0), "cells": COUNT, "model": MODEL,
    "solver": Choice("auto", "exact", "exponential_euler", "rk2", "rk4", "implicit",
                     "dormand_prince"),
    "parts": COUNT, "dendrite": DENDRITE, "start_voltage": VALUE,
    "adaptive_threshold": Or("none", Object({"step": Number(low=0), "tau": Number(above=0)},
                                            need=("step", "tau"))),
}, need=("id",))
_sub_population = _population.without("id", "kind", "layer", "cells", share=Number(low=0))
POPULATION = Object(_population.fields | {"sub": Map(Partial(_sub_population))}, need=("id",))

SITE = Or("soma", Object({"layer": TEXT, "distance": Number(low=0, high=1)},
                         one_of=("layer", "distance")))
_synapse = Object({"shape": TEXT, "tau": Number(above=0)}, need=("shape", "tau"))

_wire = Object({
    "id": NAME, "from": TEXT, "to": TEXT,
    "cells": Choice("random", "random_multi", "fixed_in", "fixed_out", "one_to_one", "all"),
    "p": Number(low=0, high=1), "count": INDEX, "weight": NOT_NEGATIVE, "delay": VALUE,
    "synapse": Tagged("shape", {"exponential": _synapse, "alpha": _synapse}),
    "site": SITE,
    "short_term": Or("none", Tagged("rule", {"depress_facilitate": Object({
        "rule": TEXT, "U": Number(above=0, high=1), "tau_recover": Number(above=0),
        "tau_facilitate": Number(low=0),
    }, need=("rule", "U", "tau_recover", "tau_facilitate"))})),
    "learning": Or("none", Tagged("rule", {"stdp": Object({
        "rule": TEXT, "a_plus": Number(low=0), "a_minus": Number(low=0),
        "tau_plus": Number(above=0), "tau_minus": Number(above=0), "w_max": Number(low=0),
        "spike_cost": Number(low=0), "fires_least": Number(low=0, high=1), "fires_most": Number(low=0, high=1),
    }, need=("rule", "a_plus", "a_minus", "tau_plus", "tau_minus", "w_max"))}, plugins=True)),
    "self": Flag(), "p_scale": Number(low=0), "chips": ANY,
})
SUB_WIRE = List(Partial(_wire.without("id", "cells", "p_scale", "chips")))
WIRE = Object(_wire.fields | {"sub": SUB_WIRE}, need=("id", "from", "to"))

PIN = Tagged("dir", {
    "in": Object({"id": NAME, "label": TEXT, "dir": TEXT, "lands": List(Object({
        "on": TEXT, "site": SITE, "p": Number(low=0, high=1), "sub": SUB_WIRE,
    }, need=("on",)))}, need=("id",)),
    "out": Object({"id": NAME, "label": TEXT, "dir": TEXT, "from": TEXT}, need=("id",)),
})


def _device(maybe=(), **settings):
    return Object({"id": NAME, "kind": TEXT} | settings, need=("id", *(key for key in settings if key not in maybe)))


def _play(**settings):
    """One way of playing patterns: a round starts every so many ms."""
    return Object({"kind": TEXT} | settings | {"every": Number(above=0)}, need=(*settings, "every"))


CHANCE = Number(low=0, high=1)
PLAY = Tagged("kind", {
    "together": _play(cells=COUNT, reliable=CHANCE),
    "in_order": _play(takes=Number(low=0), mixed=Flag()),
    "patterns": _play(count=COUNT, cells=COUNT, shared=Or("chance", CHANCE), missing=CHANCE, wrong=CHANCE,
                      spread=Number(low=0)),
})


DEVICE = Tagged("kind", {
    "background": _device(rate=NOT_NEGATIVE, inputs=INDEX),
    "stimulator": _device(pattern=Choice("pulse", "current", "spikes"), start=NOT_NEGATIVE,
                          length=NOT_NEGATIVE, size=VALUE),
    "patterns": _device(("start", "seed"), on=TEXT, play=PLAY, start=Number(low=0), seed=Number(whole=True)),
    "recorder": _device(on=List(TEXT), what=Choice("spikes", "rate")),
    "probe": _device(on=TEXT, cell=INDEX),
})

LAYER = Object({
    "id": NAME, "label": TEXT, "mode": Choice("together", "apart"),
    "sublayers": List(Object({"id": NAME, "label": TEXT, "share": Number(low=0)},
                             need=("id", "share"))),
}, need=("id",))

CHIP_REF = Object({
    "id": NAME, "use": TEXT, "n": COUNT, "full_n": COUNT, "calm": Flag(), "array": List(COUNT, least=1),
    "overrides": List(Object({"at": TEXT, "set": ANY}, need=("at", "set"))),
}, need=("id", "use"))

CHIP = Object({
    "format": ANY, "name": TEXT, "label": TEXT, "notes": TEXT, "n": COUNT,
    "full_n": COUNT, "calm": Flag(),            # the size it stands for, and whether to make up for it
    "defaults": Object({"population": Partial(_population.without("id")),
                        "wire": Partial(_wire.without("id", "from", "to")),
                        "dendrite": Partial(DENDRITE)}),
    "layers": List(LAYER), "populations": List(POPULATION), "devices": List(DEVICE),
    "chips": List(CHIP_REF), "wires": List(WIRE), "pins": List(PIN),
    "run": Object({"step": Number(above=0), "seed": Number(whole=True),
                   "length": Number(low=0)}),
    "references": Map(TEXT), "sources": List(ANY), "readouts": List(ANY), "tasks": List(ANY),
    "ext": ANY,
}, need=("format", "name"))

# What an override may change on each kind of item.
OVERRIDE = {
    "populations": Partial(POPULATION.without("id")), "wires": Partial(WIRE.without("id")),
    "devices": Partial(DEVICE.any_kind.without("id", "kind")),
    "chips": Partial(Object({"n": COUNT, "full_n": COUNT, "calm": Flag()})), "layers": Partial(LAYER.without("id")),
}

# ---------------------------------------------------------------------------
# Built-in values, used where a file says nothing. Flattening fills them in.
# ---------------------------------------------------------------------------

MODEL_DEFAULTS = {
    "lif": {"C": 250, "tau_m": 10, "E_leak": -65, "threshold": -50, "reset": -65, "refractory": 2},
    "izhikevich": {"C": 100, "k": 0.7, "v_rest": -60, "v_threshold": -40, "a": 0.03, "b": -2,
                   "c": -50, "d": 100, "v_peak": 35},
}
RESTING = {"lif": "E_leak", "izhikevich": "v_rest"}
POPULATION_DEFAULTS = {
    "model": {"name": "lif"}, "solver": "auto",
    "dendrite": {"length": 500, "diameter": 2, "membrane_resistance": 12500,
                 "inner_resistance": 50, "membrane_capacitance": 0.8, "coupling": "auto"},
}
# How often a cell should fire at first, as a share of the patterns, so that its connections can learn.
FIRES = {"fires_least": 0.25, "fires_most": 0.6}
WIRE_DEFAULTS = {
    "cells": "random", "synapse": {"shape": "exponential", "tau": 0.5}, "site": "soma",
    "short_term": "none", "learning": "none", "self": False,
}
RUN_DEFAULTS = {"step": 0.1, "seed": 0}
LAYER_ORDER = ("L1", "L23", "L4", "L5", "L6")


def json_schema():
    schema = CHIP.schema()
    schema["properties"]["format"] = {"const": 1}
    return {"$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Cortical column chip, format 1"} | schema
