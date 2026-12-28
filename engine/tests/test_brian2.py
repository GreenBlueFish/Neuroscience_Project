"""Level 4: the same small networks in Brian2, spike for spike. Skipped without Brian2."""

import json
import subprocess
import sys

import numpy as np
import pytest

from colengine import export_brian2
from chips import EXAMPLES, chip, current, pop, run, wire

pytest.importorskip("brian2")
MS = 100


def pair(model="lif", **more):
    data = json.loads((EXAMPLES / "pair.col.json").read_text("utf-8"))
    for p in data["populations"]:
        p["model"] = {"name": model}
    data["devices"] = [{"id": f"bg.{p['id']}", "kind": "background", "rate": 8, "inputs": 2500}
                       for p in data["populations"]]
    data["wires"] += [{"id": f"bg-to-{p['id']}", "from": f"bg.{p['id']}", "to": p["id"], "weight": 87.8,
                       "delay": 0.1} for p in data["populations"]]
    # one inhibitory wire back
    data["wires"].append({"id": "back", "from": "L5.pv", "to": "L5.exc", "p": 0.3, "weight": 351,
                          "delay": {"dist": "gaussian", "mean": 0.8, "variance": 0.16, "min": 0.1}})
    return data | more


def mixed():
    """Alpha synapses, a longer dendrite, distances, a current and a pulse."""
    synapse = {"shape": "alpha", "tau": 1.5}
    return chip(pop("a", 30, "pyramidal", parts=4), pop("b", 10),
                wires=[wire("ab", "a", "b", p=0.4, weight=200, delay=1.2, synapse=synapse),
                       wire("ba", "b", "a", p=0.5, weight=300, delay=0.7, site={"distance": 0.9}),
                       wire("aa", "a", "a", cells="fixed_in", count=5, weight=90, delay=2, site={"distance": 0.4})],
                inputs=[current(700), current({"dist": "gaussian", "mean": 9000, "variance": 1e6}, "b", start=20,
                                              pattern="pulse", synapse=synapse)])


@pytest.mark.parametrize("name, data", [("lif", pair()), ("izhikevich", pair("izhikevich")), ("mixed", mixed()),
                                        ("calm", pair(full_n=300, calm=True))])
def test_every_spike_in_the_first_100_ms(name, data, tmp_path):
    net = run(data)
    export_brian2(net, tmp_path / name, MS)
    subprocess.run([sys.executable, str(tmp_path / f"{name}.py")], check=True)
    theirs = np.load(tmp_path / f"{name}.spikes.npz")
    net.run(MS)
    total = 0
    for path, (times, cells) in net.spikes.items():
        ours = np.column_stack([cells, np.rint(times / net.h).astype(int)])
        other = np.column_stack([theirs[path + "/cells"], theirs[path + "/steps"]])
        ours, other = (x[np.lexsort((x[:, 1], x[:, 0]))] for x in (ours, other))
        assert len(ours) == len(other)
        assert (ours[:, 0] == other[:, 0]).all()
        assert np.abs(ours[:, 1] - other[:, 1]).max(initial=0) <= 1
        total += len(ours)
        print(path, len(ours), "spikes,", (ours[:, 1] != other[:, 1]).sum(), "one step apart")
    assert total > 50
