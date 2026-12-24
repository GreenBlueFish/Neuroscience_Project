"""Private raw-JSON parsing shared by io.py and check.py.

Reports line and column on failure and rejects NaN, Infinity and duplicate
keys (E01 / 1.2). Both io and check call this module for the shared parse, so
check never needs to import io. The only package import between the two is
one-way: from task 4, io may import check, and check never imports io.

Numbers are returned as plain ``int`` or ``float`` straight from the stdlib
reader, so a JSON ``4`` stays an ``int`` and ``4.0``/``1.5`` stay ``float``
(requirement 2.6). No literal-preserving store is used.
"""

from __future__ import annotations

import json
from typing import Any


class JsonParseError(ValueError):
    """A malformed JSON document (E01). Carries 1-based line and column."""

    def __init__(self, message: str, line: int, column: int) -> None:
        super().__init__(f"{message} (line {line}, column {column})")
        self.line = line
        self.column = column


def _reject_constant(value: str) -> Any:
    # json passes "NaN", "Infinity", "-Infinity" here; all are invalid for us.
    raise ValueError(f"{value} is not allowed")


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    seen: dict[str, Any] = {}
    for key, value in pairs:
        if key in seen:
            raise ValueError(f"duplicate key {key!r}")
        seen[key] = value
    return seen


def parse(text: str) -> Any:
    """Parse JSON text to plain data.

    Rejects ``NaN``/``Infinity`` and duplicate object keys, and raises
    :class:`JsonParseError` with line and column on any failure.
    """
    try:
        return json.loads(
            text,
            parse_constant=_reject_constant,
            object_pairs_hook=_no_duplicate_keys,
        )
    except json.JSONDecodeError as exc:
        raise JsonParseError(exc.msg, exc.lineno, exc.colno) from exc
    except ValueError as exc:
        # NaN/Infinity/duplicate-key errors have no position; report the start.
        raise JsonParseError(str(exc), 1, 1) from exc
