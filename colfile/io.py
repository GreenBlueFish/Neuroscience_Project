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

import json
import os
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


# ---------------------------------------------------------------------------
# Saving (Req 2)
# ---------------------------------------------------------------------------

def _to_json_bytes(data: Any) -> bytes:
    """Serialise plain data to the canonical save bytes.

    UTF-8, 2-space indent, ``\\n`` line ends on every OS, exactly one trailing
    newline. ``json.dumps`` always emits ``\\n``; we encode to bytes ourselves so
    no platform rewrites them to ``\\r\\n``.
    """
    text = json.dumps(data, ensure_ascii=False, indent=2)
    return (text + "\n").encode("utf-8")


def _write_temp(tmp: Path, data: bytes) -> None:
    """Write bytes to the temp file. Separated so tests can make it fail."""
    with open(tmp, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def _atomic_write(path: Path, data: bytes) -> None:
    """Write ``data`` to ``path`` atomically.

    Writes a temp file in the same directory, then renames it over the target
    (2.3). If writing or renaming fails, the old file is left intact and the temp
    file is removed, so no half-written or stray temp file remains.
    """
    tmp = path.with_name(path.name + ".tmp")
    try:
        _write_temp(tmp, data)
        os.replace(tmp, path)
    except BaseException:
        # Clean up the temp file; leave the original untouched.
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise


def _dump_chip(chip: Chip) -> dict[str, Any]:
    """Chip to plain data for saving: aliases, only set fields, document order.

    ``exclude_unset`` drops built-in defaults that were never in the file. Field
    declaration order is document order, and ``ext`` is the last field, so it is
    written last. Spreads serialise through their own serializer (always include
    ``dist``, never a null).
    """
    return chip.model_dump(by_alias=True, exclude_unset=True)


def save(chip: Chip, path: str | Path) -> None:
    """Save a chip file atomically with stable, cross-platform bytes (Req 2)."""
    path = Path(path)
    data = _dump_chip(chip)
    _atomic_write(path, _to_json_bytes(data))


# ---------------------------------------------------------------------------
# Layout files (Req 2.5)
# ---------------------------------------------------------------------------

def layout_path(chip_path: str | Path) -> Path:
    """The layout file beside a chip file: ``<name>.layout.json``.

    ``pair.col.json`` -> ``pair.layout.json`` (the ``.col`` suffix is dropped,
    not kept as ``pair.col.layout.json``).
    """
    chip_path = Path(chip_path)
    name = chip_path.name
    if name.endswith(".col.json"):
        base = name[: -len(".col.json")]
    else:
        base = chip_path.stem
    return chip_path.with_name(f"{base}.layout.json")


def read_layout(chip_path: str | Path) -> dict[str, list]:
    """Read positions from ``<name>.layout.json``.

    A missing layout file is not an error; it yields empty positions (2.5).
    """
    lpath = layout_path(chip_path)
    if not lpath.exists():
        return {}
    data = parse(lpath.read_bytes().decode("utf-8"))
    return dict(data.get("positions", {}))


def save_layout(positions: dict[str, list], chip_path: str | Path) -> None:
    """Write positions to ``<name>.layout.json`` with the chip byte rules."""
    data = {"format": CURRENT_FORMAT, "positions": positions}
    _atomic_write(layout_path(chip_path), _to_json_bytes(data))
