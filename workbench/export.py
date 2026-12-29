"""Spikes and probe voltages to a file, for programs of your own. No window code."""

import os
import tempfile
from pathlib import Path

import numpy as np


def gather(live, parts, start, end):
    """Everything a file will hold, copied, so that it can be written while the window goes on."""
    times, groups, cells = [], [], []
    for i, path in enumerate(parts):
        [(group, low, high)] = live.places.parts[path]
        t, c = live.history.get(group, start, end, low, high)
        times.append(t), cells.append(c), groups.append(np.full(len(t), i))
    empty = np.empty(0)
    times, groups, cells = (np.concatenate([empty, *x]) for x in (times, groups, cells))
    order = np.lexsort((cells, groups, times))
    calm = {g["path"]: g.get("times", 1) > 1 for g in live.flat["groups"]}
    return {"time_ms": times[order], "group": groups[order].astype(np.int64), "cell": cells[order].astype(np.int64),
            "names": np.array(parts, dtype=str), "sizes": np.array([high - low for p in parts for _, low, high in
                                                                    live.places.parts[p]], np.int64),
            "step_ms": np.array(live.flat["run"]["step"], float), "seed": np.array(live.flat["run"]["seed"]),
            "calm": np.array([calm[live.places.parts[p][0][0]] for p in parts], bool)}


def voltages(live, start, end):
    """{name of the probe: (times in ms, voltages as steps by parts)}."""
    out, h, labels = {}, live.flat["run"]["step"], live.document.state["labels"]
    for name, (began, rows) in live.runner.traces.items():
        times = np.round(began + np.arange(1, len(rows) + 1) * h, 9)
        some = (times > start) & (times <= end)
        out[labels.get(name, name)] = times[some], rows[some].copy()
    return out


def write_spikes(data, path):
    if str(path).endswith(".csv"):
        names = [_cell(name) for name in data["names"].tolist()]
        rows = zip(data["time_ms"].tolist(), data["group"].tolist(), data["cell"].tolist())
        _whole(path, lambda file: _lines(file, "time_ms,group,cell", (f"{t:.9g},{names[g]},{c}" for t, g, c in rows)))
    else:
        _whole(path, lambda file: np.savez_compressed(file, **data))


def write_voltages(data, path):
    if str(path).endswith(".csv"):
        rows = (f"{t:.9g},{_cell(name)},{part},{v:.6g}" for name, (times, volts) in data.items()
                for t, row in zip(times.tolist(), volts.tolist()) for part, v in enumerate(row))
        _whole(path, lambda file: _lines(file, "time_ms,probe,part,voltage_mV", rows))
    else:
        out = {"names": np.array(list(data), dtype=str)}
        for i, (times, volts) in enumerate(data.values()):
            out |= {f"time_ms_{i}": times, f"voltage_mV_{i}": volts}
        _whole(path, lambda file: np.savez_compressed(file, **out))


def second_name(path):
    """Where the voltages go, beside the spikes."""
    path = Path(path)
    stem = path.name.removesuffix(path.suffix).removesuffix(".spikes")
    return path.with_name(f"{stem}.voltages{path.suffix}")


def _cell(text):
    return '"' + text.replace('"', '""') + '"' if any(c in text for c in ',"\n') else text


def _lines(file, head, rows):
    file.write((head + "\n").encode())
    some = []
    for row in rows:
        some.append(row)
        if len(some) == 50000:
            file.write(("\n".join(some) + "\n").encode())
            some = []
    if some:
        file.write(("\n".join(some) + "\n").encode())


def _whole(path, write):
    """Write beside the old file first, so a failure never leaves half a file."""
    path = Path(path)
    handle, temporary = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=path.parent)
    try:
        with open(handle, "wb") as file:
            write(file)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise
