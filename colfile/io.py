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
import tempfile
from pathlib import Path
from typing import Any, Callable

from ._json import JsonParseError, parse
from .check import check_data
from .model import Chip


class CheckError(ValueError):
    """Raised by `read` when the checker finds problems; carries the list."""

    def __init__(self, problems: list) -> None:
        super().__init__(
            f"{len(problems)} problem(s) found:\n"
            + "\n".join(str(p) for p in problems)
        )
        self.problems = problems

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
    if raw.startswith(b"\xef\xbb\xbf"):
        raise JsonParseError(
            "file starts with a UTF-8 BOM; save it as UTF-8 without a BOM", 1, 1
        )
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

    # Run the checker over the plain data first; on any problem, raise an error
    # carrying the full list (so unrelated problems surface together).
    problems = check_data(data, path.name)
    if problems:
        raise CheckError(problems)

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

    Writes a **uniquely named** temp file in the same directory, then renames it
    over the target (2.3). If writing or renaming fails, the old file is left
    intact and only the temp file this call created is removed — a pre-existing
    file that save did not create is never touched (2.3, uniqueness guard).
    """
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=path.name + ".", suffix=".tmp"
    )
    os.close(fd)  # reopen through our writer (so tests can intercept it)
    tmp = Path(tmp_name)
    try:
        _write_temp(tmp, data)
        os.replace(tmp, path)
    except BaseException:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise


# Keys whose values are stored verbatim and may legitimately contain null.
_PROTECTED_KEYS = frozenset({"ext", "sources", "readouts", "tasks"})


def _is_plugin_dict(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and isinstance(value.get("name"), str)
        and value["name"].startswith("plugin:")
    )


def _prune_nulls(value: Any) -> Any:
    """Drop keys whose value is None (None means 'remove', 4) but keep nulls
    inside ext, reserved lists and plugin settings, which are stored verbatim.
    """
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if item is None:
                continue  # None optional field => leave it out
            if key in _PROTECTED_KEYS or _is_plugin_dict(item):
                out[key] = item  # verbatim, keep any nulls inside
            else:
                out[key] = _prune_nulls(item)
        return out
    if isinstance(value, list):
        return [_prune_nulls(item) for item in value]
    return value


def _reject_non_finite(value: Any, where: str = "") -> None:
    """Raise a clear ValueError if any float is NaN or infinite (2, before disk)."""
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError(
                f"cannot save a non-finite number (NaN or infinity) at {where or 'root'}"
            )
    elif isinstance(value, dict):
        for key, item in value.items():
            _reject_non_finite(item, f"{where}/{key}" if where else str(key))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            _reject_non_finite(item, f"{where}[{i}]")


def _dump_chip(chip: Chip) -> dict[str, Any]:
    """Chip to plain data for saving: aliases, only set fields, document order.

    ``exclude_unset`` drops built-in defaults that were never in the file; then
    ``_prune_nulls`` drops fields set to None while keeping verbatim nulls. Field
    declaration order is document order, and ``ext`` is the last field, so it is
    written last. Spreads serialise through their own serializer.
    """
    raw = chip.model_dump(by_alias=True, exclude_unset=True)
    return _prune_nulls(raw)


def save(chip: Chip, path: str | Path) -> None:
    """Save a chip file atomically with stable, cross-platform bytes (Req 2).

    Refuses, before touching the disk, a chip that holds a non-finite number
    anywhere (including ``ext``) or that would not load back as a valid chip.
    """
    path = Path(path)
    data = _dump_chip(chip)
    _reject_non_finite(data)              # (2) no NaN/inf, including ext
    # (3) the full live state must be a valid chip; a field forced to a bad
    # value (e.g. a plain dict where a Layer belongs) is caught here, before
    # anything touches the disk.
    Chip.model_validate(chip.model_dump(by_alias=True))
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
    Raises a clear error for a file that is not UTF-8, is not an object, has a
    bad or newer ``format``, or holds a position that is not two numbers.
    """
    lpath = layout_path(chip_path)
    if not lpath.exists():
        return {}
    raw = lpath.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise JsonParseError(
            "layout file starts with a UTF-8 BOM; save it as UTF-8 without a BOM",
            1,
            1,
        )
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise JsonParseError(
            f"layout file is not valid UTF-8: {exc.reason}", 1, 1
        ) from exc
    data = parse(text)
    if not isinstance(data, dict):
        raise ValueError(f"{lpath.name}: a layout file must be a JSON object")
    version = data.get("format")
    if version != CURRENT_FORMAT:
        raise ValueError(
            f"{lpath.name}: layout format must be {CURRENT_FORMAT}, got {version!r}"
        )
    positions = data.get("positions", {})
    if not isinstance(positions, dict):
        raise ValueError(f"{lpath.name}: `positions` must be an object")
    for key, value in positions.items():
        if (
            not isinstance(value, list)
            or len(value) != 2
            or not all(isinstance(c, (int, float)) and not isinstance(c, bool)
                       for c in value)
        ):
            raise ValueError(
                f"{lpath.name}: position for {key!r} must be two numbers [x, y]"
            )
    return dict(positions)


def save_layout(positions: dict[str, list], chip_path: str | Path) -> None:
    """Write positions to ``<name>.layout.json`` with the chip byte rules.

    Refuses a non-finite coordinate before touching the disk (2).
    """
    data = {"format": CURRENT_FORMAT, "positions": positions}
    _reject_non_finite(data)
    _atomic_write(layout_path(chip_path), _to_json_bytes(data))
