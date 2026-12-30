"""Makes pd14, two-areas, split-layers, the four learning lessons and the JSON Schema.

Run from the repo folder: python examples/make_examples.py
"""

import json
from pathlib import Path

from colfile import Spread, save
from colfile.fields import json_schema

HERE = Path(__file__).parent
PAPER = "potjans2014"
REFERENCES = {PAPER: "Potjans and Diesmann, The cell-type specific cortical microcircuit, "
                     "Cerebral Cortex 2014"}

# id, kind, published cells, background inputs per cell
POPULATIONS = [
    ("L23.exc", "pyramidal", 20683, 1600), ("L23.inh", "inhibitory", 5834, 1500),
    ("L4.exc", "stellate", 21915, 2100), ("L4.inh", "inhibitory", 5479, 1900),
    ("L5.exc", "pyramidal", 4850, 2000), ("L5.inh", "inhibitory", 1065, 1900),
    ("L6.exc", "pyramidal", 14395, 2900), ("L6.inh", "inhibitory", 2948, 2100),
]

# One row for each target. Columns are the sources in the order above, then sensory_in.
CHANCES = {
    "L23.exc": (0.101, 0.169, 0.044, 0.082, 0.032, 0, 0.008, 0, 0),
    "L23.inh": (0.135, 0.137, 0.032, 0.052, 0.075, 0, 0.004, 0, 0),
    "L4.exc": (0.008, 0.006, 0.050, 0.135, 0.007, 0.0003, 0.045, 0, 0.0983),
    "L4.inh": (0.069, 0.003, 0.079, 0.160, 0.003, 0, 0.106, 0, 0.0619),
    "L5.exc": (0.100, 0.062, 0.051, 0.006, 0.083, 0.373, 0.020, 0, 0),
    "L5.inh": (0.055, 0.027, 0.026, 0.002, 0.060, 0.316, 0.009, 0, 0),
    "L6.exc": (0.016, 0.007, 0.021, 0.017, 0.057, 0.020, 0.040, 0.225, 0.0512),
    "L6.inh": (0.036, 0.001, 0.003, 0.001, 0.028, 0.008, 0.066, 0.144, 0.0196),
}


def spread(mean, variance, low, source):
    return Spread(dist="gaussian", mean=mean, variance=variance, min=low, source=source)


def excites(source=PAPER):
    return {"weight": spread(87.8, 77.44, 0, source), "delay": spread(1.5, 0.5625, 0.1, source)}


def inhibits(source=PAPER):
    # The mean weight is published. Its spread is an estimate, 10% of the mean.
    return {"weight": spread(351.2, 1233.4144, 0, "estimate"), "delay": spread(0.8, 0.16, 0.1, source)}


def pd14():
    names = [row[0] for row in POPULATIONS]
    wires = [{"id": f"background.{name}-to-{name}", "from": f"background.{name}", "to": name}
             for name in names]
    for target, row in CHANCES.items():
        for source, p in zip(names, row):
            if p:
                wire = {"id": f"{source}-to-{target}", "from": source, "to": target, "p": p}
                if source.endswith("inh"):
                    wire |= inhibits()
                elif (source, target) == ("L4.exc", "L23.exc"):
                    wire["weight"] = spread(175.6, 308.3536, 0, "estimate")
                wires.append(wire)
    apical = {"site": {"layer": "L1"}, "p": 0.05}
    return {
        "format": 1, "name": "pd14", "label": "Potjans and Diesmann column",
        "notes": "Estimates: E_leak, start voltages, all dendrite settings, the L2 to L3 ratio of "
                 "1 to 2, p for lateral_in and top_down_in, and every spread whose source says "
                 "estimate. The rest is from the paper.",
        "n": 77169,
        "full_n": 77169,
        "defaults": {
            "population": {
                "model": {"name": "lif", "C": 250, "tau_m": 10, "E_leak": -65, "threshold": -50,
                          "reset": -65, "refractory": 2},
                "start_voltage": Spread(dist="gaussian", mean=-65, variance=25, source="estimate")},
            "wire": {"cells": "random_multi", **excites(),
                     "synapse": {"shape": "exponential", "tau": 0.5}},
        },
        "layers": [{"id": "L23", "label": "L2/3", "mode": "together",
                    "sublayers": [{"id": "L2", "share": 1}, {"id": "L3", "share": 2}]}],
        "populations": [{"id": name, "kind": kind, "layer": name.split(".")[0], "share": cells}
                        for name, kind, cells, _ in POPULATIONS],
        "devices": [{"id": f"background.{name}", "kind": "background", "rate": 8, "inputs": inputs}
                    for name, _, _, inputs in POPULATIONS],
        "wires": wires,
        "pins": [
            {"id": "sensory_in", "label": "Sensory in", "dir": "in",
             "lands": [{"on": name, "p": row[8]} for name, row in CHANCES.items() if row[8]]},
            {"id": "lateral_in", "label": "Lateral in", "dir": "in",
             "lands": [{"on": "L23.exc", "p": 0.05}, {"on": "L23.inh", "p": 0.05}]},
            {"id": "top_down_in", "label": "Top-down in", "dir": "in",
             "lands": [{"on": "L23.exc", **apical}, {"on": "L5.exc", **apical}]},
            {"id": "l23_out", "label": "L2/3 out", "dir": "out", "from": "L23.exc"},
            {"id": "l5_out", "label": "L5 out", "dir": "out", "from": "L5.exc"},
            {"id": "l6_out", "label": "L6 out", "dir": "out", "from": "L6.exc"},
        ],
        "references": REFERENCES,
    }


def two_areas():
    ends = [("senses", "relay_first"), ("relay_first", "area1/sensory_in"),
            ("area1/l6_out", "relay_first"), ("area1/l6_out", "trn"), ("relay_first", "trn"),
            ("trn", "relay_first"), ("area1/l5_out", "relay_higher"),
            ("relay_higher", "area2/top_down_in"), ("area2/l6_out", "relay_higher"),
            ("trn", "relay_higher"), ("area1/l23_out", "area2/sensory_in")]
    wires = []
    for i, (start, stop) in enumerate(ends, 1):
        wire = {"id": f"w{i}", "from": start, "to": stop}
        if start != "senses" and "/" not in stop:
            wire["p"] = 0.1
        if start == "senses":           # strong enough to make the thalamus fire
            wire["weight"] = 1000
        wires.append(wire | (inhibits("estimate") if start == "trn" else {}))
    return {
        "format": 1, "name": "two-areas", "label": "Two areas and the thalamus",
        "notes": "Estimates: p of 0.1, the input from the senses, and every weight and "
                 "delay between the areas.",
        "defaults": {"wire": excites("estimate")},
        "populations": [{"id": name, "kind": kind, "layer": "thalamus", "cells": cells}
                        for name, kind, cells in (("relay_first", "relay_first", 902),     # as in the paper
                                                  ("relay_higher", "relay_higher", 50), ("trn", "reticular", 50))],
        "devices": [{"id": "senses", "kind": "stimulator", "pattern": "spikes", "start": 100,
                     "length": 50, "size": 1000}],
        "chips": [{"id": area, "use": "pd14.col.json", "n": 2000} for area in ("area1", "area2")],
        "wires": wires,
    }


def split_layers():
    return {
        "format": 1, "name": "split-layers", "label": "One column whole, one with L2/3 split",
        "chips": [{"id": "whole", "use": "pd14.col.json", "n": 500},
                  {"id": "split", "use": "pd14.col.json", "n": 500,
                   "overrides": [{"at": "layers/L23", "set": {"mode": "apart"}},
                                 {"at": "L23.exc-to-L23.exc", "set": {"sub": []}}]}],
    }


def lesson(name, model="lif"):
    """One of the four small networks that learn. Other models need other weights to fire as often."""
    weak, strong = {"lif": (400, 800), "izhikevich": (200, 500)}[model]

    def cells(id, count, kind="stellate", **more):
        return {"id": id, "kind": kind, "layer": "thalamus" if kind == "relay_first" else "L4", "cells": count,
                "model": {"name": model if id == "out" else "lif"}} | more

    def stdp(start, **more):
        return {"rule": "stdp", "a_plus": 0.01, "a_minus": 0.0105, "tau_plus": 20, "tau_minus": 20,
                "w_max": 2 * start, "spike_cost": 0} | more

    def learns(start, weight=None, **more):
        return {"id": "learns", "from": "inputs", "to": "out", "cells": "all", "weight": weight or start,
                "delay": 1, "learning": stdp(start, **more)}

    def plays(id, on, kind, start=0, **more):
        return {"id": id, "kind": "patterns", "on": on, "play": {"kind": kind, **more}, "start": start}

    inputs, out = cells("inputs", 100, "relay_first"), cells("out", 1)
    if name == "learn-1-pair":
        words = ("Two cells that are made to fire, `out` always 5 ms after `inputs`. The weight grows a little each "
                 "time. Let `make_out` start at 95 instead, 5 ms before, and it shrinks.")
        inputs["cells"] = 1
        devices = [plays("make_inputs", "inputs", "in_order", 0, takes=0, mixed=False, every=100),
                   plays("make_out", "out", "in_order", 5, takes=0, mixed=False, every=100)]
        wires = [learns(50)]
    elif name == "learn-2-together":
        words = ("The first 50 inputs often fire at the same moment, the rest at moments of their own, all equally "
                 "often. The connections of those that fire together win. Takes about a minute of the network's time.")
        devices = [plays("together", "inputs", "together", cells=50, reliable=0.7, every=67)]
        wires = [learns(weak, a_plus=0.005, a_minus=0.00525)]
    elif name == "learn-3-order":
        words = ("The inputs fire one after another within 20 ms, again and again. The early ones become strong and "
                 "the late ones fade. Set mixed to true, and none of them wins.")
        devices = [plays("in_order", "inputs", "in_order", takes=20, mixed=False, every=100)]
        wires = [learns(weak)]
    else:
        words = ("Two patterns that share half of their inputs, in a random order. At first every cell answers to both. "
                 "After about 1,000 rounds each answers to one of them only.")
        out |= {"cells": 10, "adaptive_threshold": {"step": 1, "tau": 5000}}
        devices = [plays("patterns", "inputs", "patterns", count=2, cells=30, shared=0.5, missing=0.2, wrong=0.03,
                         spread=10, every=100)]
        start = Spread(dist="gaussian", mean=strong, variance=(strong / 5) ** 2, min=0, source="estimate")
        wires = [learns(strong, start, spike_cost=0.003),
                 {"id": "excite", "from": "out", "to": "inhibitor", "cells": "all", "weight": 8000, "delay": 0.5},
                 {"id": "inhibit", "from": "inhibitor", "to": "out", "cells": "all", "weight": 3000, "delay": 0.5}]
    return {"format": 1, "name": name, "label": {"1": "Lesson 1: one connection", "2": "Lesson 2: firing together",
                                                 "3": "Lesson 3: firing in order",
                                                 "4": "Lesson 4: telling two patterns apart"}[name[6]],
            "notes": words + " All numbers are estimates.",
            "populations": [inputs, out, *([cells("inhibitor", 1, "pv")] if name == LESSONS[3] else [])],
            "devices": devices, "wires": wires, "run": {"seed": 1}}


LESSONS = ("learn-1-pair", "learn-2-together", "learn-3-order", "learn-4-patterns")


if __name__ == "__main__":
    for chip in (pd14(), two_areas(), split_layers(), *map(lesson, LESSONS)):
        save(chip, HERE / f"{chip['name']}.col.json")
    schema = HERE.parent / "schema" / "col.schema.json"
    schema.parent.mkdir(exist_ok=True)
    schema.write_bytes((json.dumps(json_schema(), indent=2) + "\n").encode())
