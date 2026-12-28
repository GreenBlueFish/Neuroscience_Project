"""Makes pd14, two-areas, split-layers and the JSON Schema.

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


if __name__ == "__main__":
    for chip in (pd14(), two_areas(), split_layers()):
        save(chip, HERE / f"{chip['name']}.col.json")
    schema = HERE.parent / "schema" / "col.schema.json"
    schema.parent.mkdir(exist_ok=True)
    schema.write_bytes((json.dumps(json_schema(), indent=2) + "\n").encode())
