"""Reading and saving chip files, plus layout files (tasks 2, 3, 8).

Task 2 implements reading: parse with ``_json`` (line/column, no NaN/Infinity/
duplicate keys), gate the format version, run the (empty) in-memory upgrade hook
for older files, and build the :class:`~colfile.model.Chip`. Numbers keep their
``int``/``float`` type (2.6) because ``_json`` returns them as-is and the model
parses strictly.

Reading is pure data loading: it never imports or runs code from the project
folder (1.5). From task 4, ``read`` also runs the checker over the plain data
before building the model; ``io`` may import ``check`` then, and ``check`` never
imports ``io``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from ._json import JsonParseError, parse
from .model import Chip

# The highest format version this library understands.
CURRENT_FORMAT = 1

# In-memory upgrade hook (1.4). Maps an older format version to a function that
# upgrades the plain data by one step. Empty in format 1 — there is nothing to
# upgrade yet. Tests inject a made-up upgrade to exercise the mechanism.
_UPGRADES: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {}


def _apply_upgrades(data: dict[str, Any]) -> dict[str, Any]:
    """Upgrade older data in memory, one step at a time, until CURRENT_FORMAT.

    Leaves the file on disk untouched. Raises if a version cannot be reached.
    """
    seen: set[int] = set()
    while isinstance(data.get("format"), int) and data["format"] < CURRENT_FORMAT:
        version = data["format"]
        if version in seen:
            raise ValueError(f"upgrade loop at format {version}")
        seen.add(version)
        upgrade = _UPGRADES.get(version)
        if upgrade is None:
            raise ValueError(
                f"cannot read format {version}: this library understands "
                f"format {CURRENT_FORMAT} and has no upgrade from {version}"
            )
        data = upgrade(data)
    return data


def read(path: str | Path) -> Chip:
    """Read a chip file and return a :class:`Chip`.

    Raises :class:`~colfile._json.JsonParseError` on malformed JSON (1.2, E01)
    and ``ValueError`` when the format version is out of range (1.3, E02).
    """
    path = Path(path)
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise JsonParseError(
            f"file is not valid UTF-8: {exc.reason}", 1, 1
        ) from exc
    data = parse(text)

    version = data.get("format") if isinstance(data, dict) else None
    if isinstance(version, int) and version > CURRENT_FORMAT:
        raise ValueError(
            f"this file needs format {version}, but this library understands "
            f"format {CURRENT_FORMAT}"
        )
    if isinstance(version, int) and version < CURRENT_FORMAT:
        data = _apply_upgrades(data)

    # Task 4 will run the checker over `data` here before building the model.
    return Chip.model_validate(data)
