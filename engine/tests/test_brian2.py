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


def learns(model):
    """STDP with a cost on three wires, one of them inhibitory, and adaptive thresholds."""
    data = pair(model)
    rule = {"rule": "stdp", "a_plus": 0.02, "a_minus": 0.021, "tau_plus": 20, "tau_minus": 15, "w_max": 400,
            "spike_cost": 0.002}
    for w in data["wires"]:
        if w["from"].startswith("L5"):
            w["learning"] = rule | {"w_max": 3000} if w["id"] == "back" else rule
    for p in data["populations"]:
        p["adaptive_threshold"] = {"step": 1.5, "tau": 200}
    return data


@pytest.mark.parametrize("name, data", [("lif", pair()), ("izhikevich", pair("izhikevich")), ("mixed", mixed()),
                                        ("calm", pair(full_n=300, calm=True)),
                                        ("learns", learns("lif")), ("learns-iz", learns("izhikevich"))])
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
    exact = all((np.rint(t / net.h) == theirs[path + "/steps"][np.lexsort((theirs[path + "/cells"], theirs[path + "/steps"]))]).all()
                for path, (t, _) in net.spikes.items())
    changed = 0
    for k, w in enumerate(json.loads(str(np.load(tmp_path / f"{name}.npz")["about"]))["wires"]):
        if w["learning"]:
            view = net[w["path"]]
            # Brian2 still counts what arrives at the very end, which colengine does in the next step.
            sent = set(zip(*(x.tolist() for x in net._core.spikes_since(w["source"], 0))))
            in_time = [(MS * 10 - d, i) not in sent for (i, _), d in zip(view.pairs.tolist(), np.rint(view.delay * 10).astype(int))]
            ours, other, first = view.weight[in_time], theirs[f"w/{k}/weight"][in_time], view.first_weight[in_time]
            assert np.mean(in_time) > 0.9
            print(w["path"], "largest difference in weight", np.abs(ours - other).max(), "pA. Largest change", np.abs(ours - first).max())
            # A spike that is one step apart changes what is learned from it a little.
            assert np.allclose(ours, other, rtol=1e-9 if exact else 0.01, atol=1e-9 if exact else 1)
            changed += np.abs(ours - first).max() > 5
    assert changed or "learns" not in name
