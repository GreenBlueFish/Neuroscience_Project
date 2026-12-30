"""Every mistake gives exactly one problem, with the right code."""

import copy
import json
from pathlib import Path

import pytest

from colfile import check
from colfile.cli import main

EXAMPLES = Path(__file__).parent.parent / "examples"
BROKEN = sorted((EXAMPLES / "broken").glob("E*.col.json"))

BASE = {
    "format": 1, "name": "x", "n": 10,
    "layers": [{"id": "L5", "mode": "apart",
                "sublayers": [{"id": "L5a", "share": 1}, {"id": "L5b", "share": 1}]}],
    "populations": [{"id": "a", "kind": "pyramidal", "layer": "L5", "share": 1},
                    {"id": "b", "kind": "pv", "layer": "L4", "share": 1}],
    "devices": [{"id": "bg", "kind": "background", "rate": 8, "inputs": 10},
                {"id": "rec", "kind": "recorder", "on": ["a", "b"], "what": "spikes"},
                {"id": "probe", "kind": "probe", "on": "a@L5a", "cell": 0}],
    "chips": [{"id": "c", "use": "pd14.col.json", "n": 500,
               "overrides": [{"at": "L5.exc", "set": {"model": {"threshold": -45}}}]}],
    "wires": [{"id": "w", "from": "a", "to": "b", "p": 0.1, "weight": 1, "delay": 1},
              {"id": "v", "from": "bg", "to": "a", "weight": 1, "delay": 1},
              {"id": "u", "from": "b", "to": "c/sensory_in", "weight": 1, "delay": 1}],
    "pins": [{"id": "in", "dir": "in", "lands": [{"on": "a", "p": 0.1}, {"on": "c/sensory_in"}]},
             {"id": "out", "dir": "out", "from": "a"}],
    "run": {"step": 0.1}, "references": {},
}
GONE = object()


def spread(**changes):
    return {"dist": "gaussian", "mean": 1, "variance": 1} | changes


STDP = {"rule": "stdp", "a_plus": 0.01, "a_minus": 0.01, "tau_plus": 20, "tau_minus": 20, "w_max": 2}


def plays(**changes):
    play = {"kind": "patterns", "count": 2, "cells": 3, "shared": 0.5, "missing": 0, "wrong": 0, "spread": 10,
            "every": 100} | changes
    return {"id": "probe", "kind": "patterns", "on": "a", "play": {k: v for k, v in play.items() if v is not GONE}}


# code or codes, then path = new value. Several changes can be given.
CASES = [
    ("", {}),
    ("E05", {"format": True}), ("E05", {"format": "1"}), ("E02", {"format": 0}), ("E02", {"format": GONE}),
    ("E04", {"name": GONE}), ("E05", {"label": 3}), ("E05", {"n": "500"}), ("E10", {"n": 0}),
    ("E05", {"n": None}), ("E05", {"populations": None}), ("E05", {"wires": None}), ("E05", {"chips": "x"}),
    ("E05", {"references": [1]}), ("E03", {"populaton": []}), ("", {"ext": {"any": [None]}, "sources": [None]}),
    # populations
    ("E04", {"populations.0.kind": GONE}), ("E10", {"populations.1.parts": 0}), ("E10", {"populations.1.share": 0}),
    ("E05", {"populations.1.share": GONE, "populations.1.cells": "4"}), ("E05", {"populations.0.start_voltage": "x"}),
    ("E12", {"populations.1.share": GONE}), ("E14", {"populations.0.parts": 1}), ("E09", {"populations.1.solver": "rk9"}),
    ("E09", {"populations.0.model": {"name": "hh"}}), ("E03", {"populations.0.model": {"name": "lif", "treshold": 1}}),
    ("E05", {"populations.0.model": {"name": "lif", "C": "250"}}), ("E04", {"populations.0.model": {"C": 250}}),
    ("E05", {"populations.0.model": "lif"}), ("", {"populations.0.model": {"name": "plugin:x", "y": None}}),
    ("E10", {"populations.0.model": {"name": "lif", "threshold": spread(variance=-1)}}),
    ("E24", {"populations.0.model": {"name": "lif", "threshold": spread(source="z")}}),
    ("E03", {"populations.0.dendrite": {"lenght": 5}}), ("E10", {"populations.0.dendrite": {"length": -5}}),
    ("E05", {"populations.0.dendrite": {"coupling": True}}), ("", {"populations.0.dendrite": {"coupling": spread()}}),
    ("E03", {"populations.0.sub": {"L5a": {"dendrit": {}}}}), ("E08", {"populations.0.sub": {"L9": {}}}),
    ("E10", {"populations.0.sub": {"L5a": {"share": -1}}}), ("", {"populations.0.sub": {"L5b": {"share": 0}}}),
    # layers
    ("E09", {"layers.0.mode": "split"}), ("E03", {"layers.0.mod": "apart"}), ("E10", {"layers.0.sublayers.0.share": -1}),
    ("E07", {"layers.0.sublayers.0.id": "L5b", "devices.2.on": "a@L5b"}),
    # devices
    ("E04", {"devices.0.rate": GONE}), ("E03", {"devices.0.rte": 1}), ("E09", {"devices.0.kind": "laser"}),
    ("E05", {"devices.0.rate": "8"}), ("E10", {"devices.0.rate": -8}), ("E07", {"devices.1.id": "a"}),
    ("E06", {"devices.1.id": "a/b"}), ("E08", {"devices.1.on": ["ghost"]}), ("E08", {"devices.2.on": "a@L9"}),
    ("E10", {"devices.2.cell": 99}), ("", {"devices.1.on": ["c/L5.exc"]}), ("E08", {"devices.1.on": ["c/ghost"]}),
    # pins
    ("E09", {"pins.0.dir": "up"}), ("E08", {"pins.0.lands.0.on": "ghost"}), ("E10", {"pins.0.lands.0.p": 2}),
    ("E03", {"pins.0.lnds": []}), ("E04", {"pins.0.lands.0.p": GONE}), ("E07", {"pins.0.id": "b"}),
    ("E08", {"pins.1.from": "ghost"}), ("E20", {"pins.0.lands.1.p": 0.1}), ("E18", {"pins.0.lands.1.on": "c/l5_out"}),
    ("E18", {"pins.1.from": "c/sensory_in"}), ("", {"pins.1.from": GONE}), ("", {"pins.0.lands": []}),
    # chips
    ("E04", {"chips.0.use": GONE}), ("E03", {"chips.0.nn": 3}), ("E07", {"chips.0.id": "a", "wires.2": GONE, "pins.0": GONE}),
    ("E22", {"chips.0.use": "ghost.col.json"}), ("E22", {"chips.0.use": "..\\examples\\pd14.col.json"}),
    ("E04", {"chips.0.overrides.0.at": GONE}), ("E08", {"chips.0.overrides.0.at": "L5.ex"}),
    ("E08", {"chips.0.overrides.0.at": "layers/L9"}), ("E03", {"chips.0.overrides.0.set": {"modle": {}}}),
    ("E03", {"chips.0.overrides.0.set": {"model": {"tresh": 1}}}), ("E10", {"chips.0.overrides.0.set": {"parts": 0}}),
    ("E14", {"chips.0.overrides.0.set": {"parts": 1}}), ("", {"chips.0.overrides.0.set": {"cells": 5}}),
    # run and defaults
    ("E03", {"run.stp": 1}), ("E05", {"run.step": "0.1"}), ("E10", {"run.step": 0}), ("E03", {"defaults": {"wires": {}}}),
    ("E03", {"defaults": {"wire": {"wieght": 3}}}), ("E10", {"defaults": {"wire": {"p": 5}}}),
    ("", {"defaults": {"wire": {"p": 0.1, "weight": 1, "delay": 1.5}}, "wires.0.p": GONE, "wires.0.weight": GONE,
          "wires.0.delay": GONE}),
    ("", {"defaults": {"population": {"parts": 2}}, "wires.0.site": {"distance": 0.5}}),
    # wires
    ("E03", {"wires.0.wieght": 3, "wires.0.weight": GONE}), ("E05", {"wires.0.weight": None}), ("E07", {"wires.0.id": "a"}),
    ("E05", {"wires.0.synapse": None}), ("E05", {"wires.0.site": None}), ("E05", {"wires.0.self": "no"}),
    ("E05", {"wires.0.p": "lots"}), ("E10", {"wires.0.p": 10**400}), ("E10", {"wires.0.cells": "random_multi", "wires.0.p": 1}),
    ("E05", {"wires.0.cells": "fixed_in", "wires.0.count": 1.5}), ("E10", {"wires.0.cells": "fixed_in", "wires.0.count": -1}),
    ("", {"wires.0.cells": "fixed_in", "wires.0.count": 0}), ("E16", {"wires.0.cells": "fixed_in"}),
    ("E08", {"wires.0.from": "a@L9"}), ("", {"wires.0.from": "a@L5a"}), ("E08", {"wires.0.to": "rec"}),
    ("E08", {"wires.1.from": "rec"}), ("E08", {"wires.2.to": "zz/in"}), ("E08", {"wires.2.to": "c/ghost"}),
    ("E19", {"wires.2.to": "c/d/in"}), ("E18", {"wires.0.from": "in"}), ("E20", {"wires.2.site": "soma"}),
    ("E21", {"wires.2.p_scale": 50}), ("E03", {"wires.0.p_scale": 2}), ("E05", {"wires.0.sub": "x"}),
    ("E03", {"wires.0.sub": [{"from": "L5a", "pp": 1}]}), ("E08", {"wires.0.sub": [{"from": "L9"}]}), ("E04", {"wires.0.sub": [{"p": 1}]}),
    ("E03", {"wires.1.site": {"layr": "L1"}}), ("E04", {"wires.1.site": {}}), ("E10", {"wires.1.site": {"distance": 3}}),
    ("E15", {"wires.1.site": {"layer": "L6"}}), ("E15", {"wires.1.site": {"layer": "thalamus"}}), ("", {"wires.1.site": {"layer": "L1"}}),
    ("E15", {"wires.1.to": "a@L5a", "wires.1.site": {"layer": "L5b"}}), ("", {"wires.1.to": "a@L5b", "wires.1.site": {"layer": "L5a"}}),
    ("E09", {"wires.0.synapse": {"shape": "square", "tau": 1}}), ("E04", {"wires.0.synapse": {"shape": "alpha"}}),
    ("E04", {"wires.0.short_term": {}}), ("E09", {"wires.0.learning": {"rule": "hebb"}}), ("", {"wires.0.learning": "none"}),
    ("E10", {"wires.0.short_term": {"rule": "depress_facilitate", "U": 2, "tau_recover": 1, "tau_facilitate": 0}}),
    ("E05 E08", {"wires.0.to": "ghost", "wires.0.synapse": {"shape": [1], "tau": 1}}),
    # learning
    ("", {"wires.0.learning": STDP}), ("", {"wires.0.learning": STDP | {"spike_cost": 0.003, "fires_most": 0.5}}),
    ("E04", {"wires.0.learning": {"rule": "stdp", "a_plus": 1, "a_minus": 1, "tau_plus": 1, "tau_minus": 1}}),
    ("E10", {"wires.0.learning": STDP | {"spike_cost": -1}}), ("E10", {"wires.0.learning": STDP | {"fires_least": 25}}),
    ("E20", {"wires.1.learning": STDP}), ("", {"wires.1.learning": "none"}), ("", {"defaults": {"wire": {"learning": STDP}}}),
    ("", {"populations.0.adaptive_threshold": {"step": 1, "tau": 5000}}), ("", {"populations.0.adaptive_threshold": "none"}),
    ("E04", {"populations.0.adaptive_threshold": {"step": 1}}), ("E10", {"populations.0.adaptive_threshold": {"step": 1, "tau": 0}}),
    ("", {"devices.2": plays()}), ("", {"devices.2": plays(shared="chance")}), ("E08", {"devices.2": plays() | {"on": "ghost"}}),
    ("E10", {"devices.2": plays(cells=6)}), ("E10", {"devices.2": plays(count=9)}), ("", {"devices.2": plays(count=9, shared="chance")}),
    ("E10", {"devices.2": plays(spread=300)}), ("E09", {"devices.2": plays(kind="songs")}), ("E04", {"devices.2": plays(count=GONE)}),
    ("E10", {"devices.2": plays(missing=2)}), ("", {"devices.2": plays() | {"start": 5, "seed": 3}}),
    ("E08", {"wires.1.from": "probe", "devices.2": plays()}),
    # spreads
    ("E04", {"wires.0.weight": {"mean": 1, "variance": 1}}), ("E05", {"wires.0.weight": spread(dist=[1])}),
    ("E09", {"wires.0.weight": spread(dist="uniform")}), ("E05", {"wires.0.weight": spread(source=3)}),
    ("E24", {"wires.0.delay": spread(min=0.1, source="z")}), ("", {"wires.0.weight": spread(source="estimate")}),
    ("E05", {"wires.0.weight": spread(data={"mean": "x", "variance": 1})}),
    ("", {"wires.0.weight": spread(mean=0, min=4.7)}), ("E11", {"wires.0.weight": spread(mean=0, min=4.8)}),
    ("E11", {"wires.0.weight": spread(mean=0, max=-4.8)}), ("E11", {"wires.0.weight": spread(min=3, max=2)}),
    ("E11", {"wires.0.weight": spread(variance=0, min=2)}), ("", {"wires.0.weight": spread(variance=0, min=1)}),
    # values a field can never hold
    ("E11", {"wires.0.weight": spread(mean=-50)}), ("", {"wires.0.weight": spread(mean=-1)}),
    ("E11", {"populations.0.model": {"name": "lif", "C": spread(mean=-5, variance=0.01)}}),
    ("E11", {"populations.0.model": {"name": "lif", "C": spread(mean=0, variance=0)}}),
    ("E25", {"wires.0.delay": spread(mean=-50)}), ("E11", {"wires.0.delay": spread(min=3, max=2)}),
    ("E10", {"devices.0": {"id": "bg", "kind": "stimulator", "pattern": "spikes", "start": 0, "length": 1, "size": -5}}),
    ("E11", {"devices.0": {"id": "bg", "kind": "stimulator", "pattern": "spikes", "start": 0, "length": 1, "size": spread(mean=-50)}}),
    ("", {"devices.0": {"id": "bg", "kind": "stimulator", "pattern": "current", "start": 0, "length": 1, "size": -5}}),
    ("E16", {"wires.0.to": "a", "wires.0.cells": "one_to_one"}),
    ("", {"wires.0.to": "a", "wires.0.cells": "one_to_one", "wires.0.self": True}),
    ("E25", {"wires.0.delay": spread(mean=0.05, variance=0.0001, max=0.09)}), ("E25", {"wires.0.delay": spread(mean=0.05, variance=0)}),
    ("", {"wires.0.delay": spread(mean=0.05, min=0.1)}),
]


def change(chip, changes):
    # Deletions from lists come last, so the numbers in the paths stay right.
    for path, value in sorted(changes.items(), key=lambda pair: pair[1] is GONE):
        *parents, last = [int(key) if key.isdigit() else key for key in path.split(".")]
        place = chip
        for key in parents:
            place = place[key]
        if value is GONE:
            del place[last]
        else:
            place[last] = value


def problems(chip):
    return check(EXAMPLES / "test.col.json", chip)


@pytest.mark.parametrize("codes, changes", CASES, ids=lambda v: v if isinstance(v, str) else ", ".join(v) or "nothing")
def test_one_mistake_one_problem(codes, changes):
    chip = copy.deepcopy(BASE)
    change(chip, changes)
    assert sorted(p.code for p in problems(chip)) == codes.split()


@pytest.mark.parametrize("file", BROKEN, ids=lambda f: f.name[:3])
def test_broken_examples(file, capsys):
    assert [p.code for p in check(file)] == [file.name[:3]]
    assert main(["check", str(file)]) == 1
    assert file.name[:3] in capsys.readouterr().out


def test_there_is_a_broken_example_for_every_code():
    assert [f.name[:3] for f in BROKEN] == [f"E{i:02}" for i in range(1, 29)]


def test_3_1_all_problems_at_once():
    chip = copy.deepcopy(BASE)
    change(chip, {"populations.0.shaer": 1, "wires.0.to": "ghost"})
    assert [p.code for p in problems(chip)] == ["E03", "E08"]


def test_3_2_and_3_3_message(tmp_path):
    chip = json.loads((EXAMPLES / "pair.col.json").read_text("utf-8"))
    chip["wires"][0]["to"] = "L5.pvv"
    assert str(check("pair.col.json", chip)[0]) == (
        'E08  pair.col.json  wires/w1/to\n'
        '     "L5.pvv" does not exist in this chip.\n'
        '     Did you mean "L5.pv"?')


def test_3_4_never_complains_about_size():
    assert problems(copy.deepcopy(BASE) | {"n": 2**80}) == []


def test_6_2_reports_the_full_loop(tmp_path):
    for name, use in ("a", "b"), ("b", "c"), ("c", "a"):
        (tmp_path / f"{name}.col.json").write_text(json.dumps(
            {"format": 1, "name": name, "chips": [{"id": "x", "use": f"{use}.col.json"}]}))
    [problem] = check(tmp_path / "a.col.json")
    assert problem.code == "E23"
    assert "a.col.json > b.col.json > c.col.json > a.col.json" in problem.message


def test_problems_in_an_inner_file_are_reported_once(tmp_path):
    (tmp_path / "in.col.json").write_text(json.dumps(
        {"format": 1, "name": "in", "populations": [{"id": "a", "kind": "pvv", "layer": "L5", "cells": 1}]}))
    chip = {"format": 1, "name": "out", "chips": [{"id": i, "use": "in.col.json"} for i in "xyz"]}
    assert [p.code for p in check(tmp_path / "out.col.json", chip)] == ["E09"]
