"""Checkpoints: full copies of a column that you can go back to.

Each is one small file in `name.checkpoints`, beside the column. Nothing here ever
deletes one unless you ask.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from colfile import save, save_canvas
from colfile.io import DRAWING
from colfile.io import _write



@dataclass
class Checkpoint:
    path: Path
    name: str
    made: str

    @property
    def when(self):
        try:
            return datetime.fromisoformat(self.made).strftime("%b %d, %Y, %H:%M:%S")
        except ValueError:
            return self.made


def folder(document):
    return document.path.parent / f"{document.name}.checkpoints"


def make(document, name="", state=None):
    """Keep the column as it is now. With no name, the date and time are the name."""
    now = datetime.now()
    state = state or document.state
    place = folder(document)
    place.mkdir(exist_ok=True)
    path, i = place / f"{now:%Y-%m-%d_%H-%M-%S}.json", 2
    while path.exists():
        path, i = place / f"{now:%Y-%m-%d_%H-%M-%S}_{i}.json", i + 1
    point = Checkpoint(path, name.strip() or f"{now:%b %d, %Y, %H:%M:%S}", now.isoformat(timespec="microseconds"))
    _write({"checkpoint": 1, "name": point.name, "made": point.made} | dict(state), path)
    return point


def every(document):
    """All of them, newest first. One that cannot be read is left out."""
    out = []
    for path in folder(document).glob("*.json"):
        try:
            data = json.loads(path.read_text("utf-8"))
            out.append(Checkpoint(path, str(data["name"]), str(data["made"])))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(out, key=lambda c: (c.made, c.path.name), reverse=True)


def look(point):
    """What the column was at a checkpoint."""
    data = json.loads(point.path.read_text("utf-8"))
    return {key: data.get(key, {}) for key in ("chip", *DRAWING)}


def go_back(document, point):
    """Return to a checkpoint, after keeping what is there now as one too."""
    state = look(point)
    if document.state["chip"] == state["chip"] and all(document.state[k] == state[k] for k in state):
        return None
    kept = make(document, f'Before going back to "{point.name}"')
    document.replace(state, "Go back")
    return kept


def save_as(document, point, name):
    """Make a new column from a checkpoint, in the same folder so its columns are still found."""
    path = document.path.parent / f"{name}.col.json"
    if path.exists():
        raise FileExistsError(f"{path.name} already exists.")
    state = look(point)
    save(state["chip"] | {"name": name}, path)
    save_canvas(state, path)
    return path


def rename(point, name):
    if name.strip():
        data = json.loads(point.path.read_text("utf-8"))
        _write(data | {"name": name.strip()}, point.path)


def delete(point):
    point.path.unlink(missing_ok=True)
