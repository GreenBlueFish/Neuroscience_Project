"""The list of what was done in a run, as it is saved in the layout file and in checkpoints.

It holds the drawing as the run began, then every pulse, every change and every value given to
one cell, each with its time in ms. No window code.
"""

import copy
import hashlib
import json

from colfile import flatten

from .runner import Event


def difference(old, new, path=()):
    """What turns one drawing into another: [[path, value]], or [[path]] where something is gone."""
    if type(old) is type(new):
        if isinstance(new, dict):
            out = [[[*path, key]] for key in old if key not in new]
            for key in new:
                out += difference(old[key], new[key], (*path, key)) if key in old else [[[*path, key], new[key]]]
            return out
        if isinstance(new, list) and len(old) == len(new):
            return [change for i, pair in enumerate(zip(old, new)) for change in difference(*pair, (*path, i))]
        if old == new:
            return []
    return [[list(path), new]]


def apply(chip, changes):
    """The drawing after these changes. The old one stays as it is."""
    root = {"chip": copy.deepcopy(chip)}
    for path, *value in changes:
        at, keys = root, ["chip", *path]
        for key in keys[:-1]:
            at = at[key]
        if value:
            at[keys[-1]] = copy.deepcopy(value[0])
        else:
            del at[keys[-1]]
    return root["chip"]


def mark(flat):
    """A short sign of everything that decides the spikes, to notice when another file changed."""
    text = json.dumps([flat[key] for key in ("run", "populations", "wires")], sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def to_file(log):
    """A run as plain data."""
    out, chip = [], log.chip
    for e in log.events:
        item = {"at": round(e.step * log.h, 9)}
        if e.kind == "pulse":
            item["pulse"] = dict(zip(("group", "spikes", "every", "share"), e.data))
        elif e.kind == "cell":
            item["cell"] = dict(zip(("group", "cell", "set"), e.data))
        else:
            changes = difference(chip, e.chip)
            chip = e.chip
            if not changes:             # the file of a box changed, and that is not kept here
                item["outside"] = True
            else:
                item["change"] = changes
        out.append(item)
    return {"chip": log.chip, "mark": mark(log.flat), "events": out}


def from_file(run, path):
    """(first network, its drawing, events, is every file still the same).

    Raises ValueError when it makes no sense, and ChipError when a drawing in it cannot run.
    """
    damaged = "The list of this run is damaged, so it cannot be repeated."
    try:
        chip = run["chip"]
        first = now = flatten(str(path), chip)
        h, here, events = now["run"]["step"], chip, []
        same = run.get("mark") == mark(first)
        for item in run["events"]:
            step = round(item["at"] / h)
            if step < 0:
                raise ValueError(damaged)
            if "pulse" in item:
                p = item["pulse"]
                if not all(type(p[key]) in (int, float) and p[key] >= 0 for key in ("spikes", "every", "share")):
                    raise ValueError(damaged)
                events.append(Event(step, "pulse", (p["group"], int(p["spikes"]), p["every"], p["share"])))
            elif "cell" in item:
                c = item["cell"]
                events.append(Event(step, "cell", (c["group"], int(c["cell"]), dict(c["set"]))))
            elif "change" in item:
                here = apply(here, item["change"])
                now = flatten(str(path), here)
                events.append(Event(step, "change", (), now, here))
            else:
                same = False
        return first, chip, events, same
    except (KeyError, TypeError, IndexError, AttributeError) as error:
        raise ValueError(damaged) from error
