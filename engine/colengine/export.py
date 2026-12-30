"""Writes the same network as a Brian2 script, to check one simulator against the other."""

import json
from pathlib import Path

import numpy as np

from .rules import STDP

SCRIPT = '''"""Runs a network exported from colengine in Brian2, with the same synapses and input.

Usage: python {name}.py
It prints each population's spike count and saves every spike in {name}.spikes.npz.
"""

import json
from pathlib import Path

import numpy as np
from brian2 import (Network, NeuronGroup, SpikeMonitor, Synapses, defaultclock, ms,
                    network_operation, prefs, second)

prefs.codegen.target = "numpy"
HERE = Path(__file__).parent
data = np.load(HERE / "{name}.npz")
about = json.loads(str(data["about"]))
h = about["h"]
defaultclock.dt = h * ms

MODELS = {{
    "lif": ("dv/dt = ((E_leak - v) / tau_m + I / C) / ms : 1 (unless refractory)", "v >= threshold",
            "v = reset", "rk4"),
    "izhikevich": ("dv/dt = (k*(v - v_rest)*(v - v_threshold) - u + I) / C / ms : 1\\n"
                   "du/dt = a*(b*(v - v_rest) - u) / ms : 1", "v >= v_peak", "v = c; u += d", "rk2"),
}}


def group(p):
    pieces, channels = p["parts"] - 1, p["channels"]
    slope, threshold, reset, method = MODELS[p["model"]]
    lines = [slope]

    def total(part):
        # Synaptic currents fade exactly inside a step, as they do in colengine.
        return " + ".join([f"x{{part}}"] + [
            f"(I{{k}}" + (f" + J{{k}}*inside" if alpha else "") + f")*exp(-inside/{{tau!r}})"
            for k, (where, alpha, tau) in enumerate(channels) if where == part])

    lines.append(f"inside = t/ms - t_in_timesteps*{{h!r}} : 1")
    lines.append("I = " + total(0) + (" + link_soma*(d1 - v)" if pieces else "") + " : 1")
    for i in range(1, pieces + 1):
        flow = f"- leak*(d{{i}} - rest) + " + (f"link*(d{{i - 1}} - d{{i}})" if i > 1 else "link_soma*(v - d1)")
        if i < pieces:
            flow += f" + link*(d{{i + 1}} - d{{i}})"
        lines.append(f"dd{{i}}/dt = ({{total(i)}} {{flow}}) / capacitance / ms : 1")
    for k, (_, alpha, _) in enumerate(channels):
        lines += [f"I{{k}} : 1"] + ([f"J{{k}} : 1"] if alpha else [])
    lines += [f"x{{i}} : 1" for i in range(pieces + 1)]
    if p["adapts"]:
        lines.append("raised : 1")
        threshold = threshold.replace("threshold", "threshold + raised")
        lines[0] = lines[0].replace("v_threshold", "(v_threshold + raised)")
        reset += "; raised += raise_by"
    names = [key.split("/")[2] for key in data.files if key.startswith(f"p/{{p['number']}}/")]
    lines += [f"{{name}} : 1" for name in names if name not in ("first", "kicks", "steady", "refractory", "raise_fade")]
    more = {{}}
    if p["model"] == "lif":
        lines.append("wait : second")
        more["refractory"] = "wait"
    G = NeuronGroup(p["cells"], "\\n".join(lines), threshold=threshold, reset=reset, method=method, **more)
    for name in names:
        value = data[f"p/{{p['number']}}/{{name}}"]
        if name == "refractory":        # Brian2 lets go one step sooner than colengine
            G.wait = (np.floor(value / h + 0.5) + 1) * h * ms
        elif name == "first":
            rows = ["v"] + (["u"] if p["model"] == "izhikevich" else []) + [f"d{{i + 1}}" for i in range(pieces)]
            for row, start in zip(rows, value):
                setattr(G, row, start)
        elif name not in ("kicks", "steady", "raise_fade"):
            setattr(G, name, value)
    return G


groups = [group(p) for p in about["populations"]]
synapses = []
for k, w in enumerate(about["wires"]):
    row = ("J" if w["alpha"] else "I") + str(w["channel"])
    if w["learning"]:                   # x and y are the memories of the connection and of the cell
        a_plus, a_minus, tau_plus, tau_minus, w_max, cost = w["learning"]
        S = Synapses(groups[w["source"]], groups[w["target"]],
                     f"w : 1\\ndx/dt = -x / ({{tau_plus}}*ms) : 1 (event-driven)\\n"
                     f"dy/dt = -y / ({{tau_minus}}*ms) : 1 (event-driven)",
                     on_pre=f"{{row}}_post += {{w['scale']!r}} * w; w = clip(w - {{a_minus * w_max!r}} * y, 0, {{w_max}}); x += 1",
                     on_post=f"w = clip(w + ({{a_plus}} * x - {{cost}}) * {{w_max}}, 0, {{w_max}}); y += 1")
        # A spike of colengine that arrives between two steps comes after the firing of the first one.
        S.post.order = -1
    else:
        S = Synapses(groups[w["source"]], groups[w["target"]], "w : 1", on_pre=f"{{row}}_post += {{w['scale']!r}} * w")
    i, j, weight, delay = (data[f"w/{{k}}/{{name}}"] for name in ("i", "j", "weight", "delay"))
    if len(i):
        S.connect(i=i, j=j)
        S.w = weight
        S.pre.delay = delay * h * ms
        synapses.append((k, S))


@network_operation(when="start")
def devices(t):
    step = int(round(float(t / ms) / h))
    for p, G in zip(about["populations"], groups):
        kicks, steady = data_kicks[p["number"]], data_steady[p["number"]]
        for k, (_, alpha, _) in enumerate(p["channels"]):
            row = ("J" if alpha else "I") + str(k)
            getattr(G, row + "_")[:] += kicks[step, k]
        for i in range(p["parts"]):
            getattr(G, f"x{{i}}_")[:] = steady[step, i]
        if p["adapts"]:
            G.raised_[:] *= data[f"p/{{p['number']}}/raise_fade"]


@network_operation(when="after_groups")
def fade():
    for p, G in zip(about["populations"], groups):
        for k, (_, alpha, tau) in enumerate(p["channels"]):
            I = getattr(G, f"I{{k}}_")
            if alpha:
                J = getattr(G, f"J{{k}}_")
                I[:] = (I[:] + h * J[:]) * np.exp(-h / tau)
                J[:] *= np.exp(-h / tau)
            else:
                I[:] *= np.exp(-h / tau)


data_kicks = [data[f"p/{{p['number']}}/kicks"] for p in about["populations"]]
data_steady = [data[f"p/{{p['number']}}/steady"] for p in about["populations"]]
monitors = [SpikeMonitor(G) for G in groups]
net = Network(groups, [S for _, S in synapses], monitors, devices, fade)
net.run(about["steps"] * h * ms)

out = {{}}
for p, monitor in zip(about["populations"], monitors):
    # Brian2 labels a spike with the start of its step and colengine with the end.
    out[p["path"] + "/steps"] = np.rint(np.asarray(monitor.t / ms) / h).astype(int) + 1
    out[p["path"] + "/cells"] = np.asarray(monitor.i)
    print(p["path"], len(monitor.i), "spikes")
for k, S in synapses:                   # the weights at the end, in the order they came in
    out[f"w/{{k}}/weight"] = np.asarray(S.w)
np.savez(HERE / "{name}.spikes.npz", **out)
'''


def export_brian2(net, path, ms):
    """Write path.py and path.npz, which run `net` from now for this many ms in Brian2.

    The network must not have started, so that no spikes are on their way.
    """
    if net._plan.patterns:
        raise ValueError("A network with a Patterns part cannot be exported yet.")
    if net._core.now:
        raise ValueError("Export a network before running it.")
    path, plan, core, steps = Path(path), net._plan, net._core, net._steps(ms)
    data, populations, wires = {}, [], []
    for p in plan.populations:
        if p.python:
            raise ValueError(f"{p.path} uses a Python model, which Brian2 does not know.")
        kicks, steady = core.input_trace(p.number, steps)
        adapts = plan.flat_of[p.path].get("adaptive_threshold")
        rows = dict(p.settings, first=core.values(p.number), kicks=kicks, steady=steady)
        if p.parts > 1:
            from .plan import dendrite_rows
            names = ("leak", "capacitance", "link_soma", "link", "rest")
            rows |= dict(zip(names, dendrite_rows(p.dendrite, p.parts)))
        if adapts:
            rows |= {"raise_by": np.full(p.cells, float(adapts["step"])),
                     "raise_fade": np.full(p.cells, np.exp(-net.h / adapts["tau"]))}
        data |= {f"p/{p.number}/{name}": row for name, row in rows.items()}
        populations.append({"path": p.path, "number": p.number, "cells": p.cells, "model": p.model,
                            "parts": p.parts, "channels": core.channels(p.number), "adapts": bool(adapts)})
    flat = {w["path"]: w for w in plan.flat["wires"]}
    for wire in plan.wires.values():
        if wire.number < 0:
            continue
        w = flat[wire.path]
        rule = None if w["learning"] == "none" else [float(w["learning"].get(key, 0)) for key in STDP]
        if w["short_term"] != "none" or rule and w["learning"]["rule"] != "stdp":
            raise ValueError(f"{wire.path} has short-term change or a learning rule of your own, which is not exported.")
        view = net[wire.path]
        pairs, weight, delay = view.pairs, view.weight, np.rint(view.delay / net.h)
        for a, first_a in plan._landings(wire.source):
            for b, first_b in plan._landings(wire.target):
                mine = ((pairs[:, 0] >= first_a) & (pairs[:, 0] < first_a + a.cells)
                        & (pairs[:, 1] >= first_b) & (pairs[:, 1] < first_b + b.cells))
                channel = plan._channel(b, flat[wire.path])[1]
                _, alpha, tau = core.channels(b.number)[channel]
                k = len(wires)
                wires.append({"source": a.number, "target": b.number, "channel": channel, "alpha": alpha,
                              "scale": a.sign * (np.e / tau if alpha else 1), "learning": rule, "path": wire.path})
                data |= {f"w/{k}/i": pairs[mine, 0] - first_a, f"w/{k}/j": pairs[mine, 1] - first_b,
                         f"w/{k}/weight": weight[mine],
                         f"w/{k}/delay": delay[mine]}
    about = {"h": net.h, "steps": steps, "populations": populations, "wires": wires}
    np.savez(path.with_suffix(".npz"), about=json.dumps(about), **data)
    path.with_suffix(".py").write_text(SCRIPT.format(name=path.stem), encoding="utf-8")
