"""Private raw-JSON parsing shared by io.py and check.py.

Reports line and column on failure and rejects NaN, Infinity, numbers that
overflow to infinity, and duplicate keys (E01 / 1.2). For a duplicate key or a
bad constant it names the offending key/value and reports the real line and
column of that token, never a line 1 / column 1 stand-in.

Both io and check call this module for the shared parse, so check never needs to
import io. The only package import between the two is one-way: from task 4, io
may import check, and check never imports io.

Numbers are returned as plain ``int`` or ``float`` straight from the stdlib
reader, so a JSON ``4`` stays an ``int`` and ``4.0``/``1.5`` stay ``float``
(requirement 2.6).
"""

from __future__ import annotations

import json
import math
import re
from typing import Any


class JsonParseError(ValueError):
    """A malformed JSON document (E01). Carries 1-based line and column."""

    def __init__(self, message: str, line: int, column: int) -> None:
        super().__init__(f"{message} (line {line}, column {column})")
        self.line = line
        self.column = column


class _LocatedToken(ValueError):
    """Internal: an error about a specific token we must locate in the text."""

    def __init__(self, message: str, token: str, *, last: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.token = token
        self.last = last  # locate the last occurrence (duplicate keys) vs first


def _line_col(text: str, offset: int) -> tuple[int, int]:
    """1-based line and column of a character offset."""
    line = text.count("\n", 0, offset) + 1
    last_nl = text.rfind("\n", 0, offset)
    column = offset - last_nl  # offset - (-1) == offset + 1 when no newline
    return line, column


def _locate(text: str, token: str, *, last: bool) -> tuple[int, int]:
    offset = text.rfind(token) if last else text.find(token)
    if offset < 0:
        return 1, 1
    return _line_col(text, offset)


def _reject_constant(value: str) -> Any:
    # json passes "NaN", "Infinity", "-Infinity" here; all are invalid for us.
    raise _LocatedToken(f"{value} is not allowed", value)


def _reject_overflow_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise _LocatedToken(f"{value} overflows to infinity", value)
    return number


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    seen: dict[str, Any] = {}
    for key, value in pairs:
        if key in seen:
            raise _LocatedToken(
                f"duplicate key {key!r}", f'"{key}"', last=True
            )
        seen[key] = value
    return seen


# Maximum container nesting we will parse. Deeper than any real chip file, and
# shallow enough to reject pathological input deterministically on every
# platform and Python version (the C parser's own recursion limit varies).
MAX_DEPTH = 200


def _check_depth(text: str) -> None:
    """Reject input nested deeper than ``MAX_DEPTH`` before handing it to json.

    Scans brackets outside of strings so the limit is enforced the same way on
    every OS and interpreter, rather than relying on a ``RecursionError``.
    """
    depth = 0
    offset = 0
    in_string = False
    escaped = False
    for offset, ch in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                line, column = _line_col(text, offset)
                raise JsonParseError(
                    f"JSON is nested too deeply to parse (over {MAX_DEPTH} levels)",
                    line,
                    column,
                )
        elif ch in "]}":
            if depth > 0:
                depth -= 1


def parse(text: str) -> Any:
    """Parse JSON text to plain data.

    Rejects ``NaN``/``Infinity``, overflowing numbers and duplicate object keys,
    and raises :class:`JsonParseError` with line and column on any failure.
    """
    _check_depth(text)
    try:
        return json.loads(
            text,
            parse_constant=_reject_constant,
            parse_float=_reject_overflow_float,
            object_pairs_hook=_no_duplicate_keys,
        )
    except json.JSONDecodeError as exc:
        raise JsonParseError(exc.msg, exc.lineno, exc.colno) from exc
    except _LocatedToken as exc:
        line, column = _locate(text, exc.token, last=exc.last)
        raise JsonParseError(exc.message, line, column) from exc
    except RecursionError as exc:
        raise JsonParseError(
            "JSON is nested too deeply to parse", 1, 1
        ) from exc
