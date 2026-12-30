"""What changed between a running network and an edited chip, and whether it can go on."""

from colfile import fields as F

LIVE = {"background": ("rate",), "stimulator": ("size",),       # device settings that can change
        "patterns": ("play", "start", "seed")}
WORDS = {"cells": "the number of cells in", "start": "the number of cells in", "parts": "the parts of",
         "solver": "the method of", "start_voltage": "the start voltage of", "model": "the neuron model of",
         "kind": "the kind of", "layer": "the layer of", "reaches": "the layers around",
         "p": "the chance of connecting in", "times": "the inputs of", "synapse": "the synapse of",
         "site": "where it lands, in", "learning": "the learning rule of", "delay": "the delay from a device in"}


def compare(plan, new):
    """Returns (changes as [(path, {name: value}, own)], listeners as [(old, new)], reason).

    `own` lists the settings that a part of a split layer draws for itself, if that changed.
    The reason says in words what needs a new network, or is None.
    """
    old, jobs = plan.flat, []
    for key, words in (("step", "the time step"), ("seed", "the seed")):
        if old["run"][key] != new["run"][key]:
            return [], [], words
    for kind, one in (("groups", None), ("populations", _population), ("wires", _wire)):
        before, after = ([item["path"] for item in flat[kind]] for flat in (old, new))
        if before != after:
            odd = [path for path in after if path not in before] or [path for path in before if path not in after]
            return [], [], (f"{odd[0]} was {'added' if odd[0] in after else 'removed'}" if odd else "the order")
        for a, b in zip(old[kind], new[kind]):
            change, reason = one(plan, a, b) if one else _same(a, b)
            if reason:
                return [], [], f"{WORDS.get(reason, reason + ' of')} {a['path']}"
            own = b.get("own_seeds") if a.get("own_seeds") != b.get("own_seeds") else None
            if change or own is not None:
                jobs.append((a["path"], change, own))

    listens = lambda d: d["kind"] in ("recorder", "probe")
    before, after = ({d["path"]: d for d in flat["devices"]} for flat in (old, new))
    listeners = []
    for path in dict.fromkeys([*before, *after]):
        a, b = before.get(path), after.get(path)
        if a == b:
            continue
        if all(d is None or listens(d) for d in (a, b)):
            listeners.append((a, b))
            continue
        if not a or not b:
            return [], [], f"{path} was {'added' if b else 'removed'}"
        change = _changed(a, b)
        gone = {key for key, value in change.items() if value is None} - {"start", "seed"}
        if a["kind"] != b["kind"] or not set(change) <= set(LIVE[a["kind"]]) or gone:
            return [], [], f"the timing or kind of {path}"
        jobs.append((path, change, None))
    return jobs, listeners, None


def _changed(a, b):
    return {key: b.get(key) for key in dict.fromkeys([*a, *b]) if a.get(key) != b.get(key)}


def _same(a, b):
    return {}, next(iter(_changed(a, b)), None)


def _wire(plan, a, b):
    change = _changed(a, b)
    live = ("weight",) if a["from"] in plan.devices else ("weight", "delay", "learning", "short_term")
    rule = change.get("learning", "none")
    if rule != "none" and rule["rule"].startswith("plugin:") and rule["rule"][7:] not in plan.rules:
        return {}, "learning"
    return change, next((key for key in change if key not in live), None)


def _population(plan, a, b):
    change = _changed(a, b)
    model, dendrite, start, own = (change.pop(key, None) for key in ("model", "dendrite", "start_voltage",
                                                                    "own_seeds"))
    adapts = {key: change.pop(key) for key in ("adaptive_threshold",) if key in change}
    if change:
        return {}, next(iter(change))
    [p] = plan.members[a["path"]] if a["path"] in plan.members else [None]
    if a["model"]["name"] != b["model"]["name"]:
        return {}, "model"
    rest = p.python.resting if p.python else F.RESTING[p.model]
    defaults = p.python.defaults if p.python else {}
    # A start voltage that was not given follows the resting voltage, and only matters at the start.
    follows = all(x["start_voltage"] in ("resting", (defaults | x["model"]).get(rest)) for x in (a, b))
    if start is not None and not follows:
        return {}, "start_voltage"
    out = _changed(defaults | a["model"], defaults | b["model"]) if model else {}
    if dendrite:
        out |= _changed(a["dendrite"], b["dendrite"])
    if own is not None:                 # these are drawn again, even when the spread is the same
        moved = set(a["own_seeds"]) ^ set(b["own_seeds"])
        if "start_voltage" in moved and F.is_spread(b["start_voltage"]):
            return {}, "start_voltage"
        out |= {key: value for part in (b["model"], b.get("dendrite", {})) for key, value in part.items()
                if key in moved and F.is_spread(value)}
    return ({}, "model") if None in out.values() else (out | adapts, None)
