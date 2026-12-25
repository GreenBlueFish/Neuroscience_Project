"""Private raw-JSON parsing shared by io.py and check.py.

Reports line and column on failure and rejects NaN, Infinity, numbers that
overflow to infinity, integers too long to convert, and duplicate keys
(E01 / 1.2). Positions come from a small position-tracking tokenizer that is
only run on the error path, so a well-formed file never pays for it. The
tokenizer finds the exact offending token (the second of a duplicate key, the
real bare ``NaN`` rather than the word inside a string, the overlong number).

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
from typing import Any, Iterator

# Allow the stdlib to convert long integer literals; _json flags overlong ones
# itself (below) with a precise position instead of letting CPython's
# int-string limit raise a positionless ValueError.
_MAX_INT_DIGITS = 4300


class JsonParseError(ValueError):
    """A malformed JSON document (E01). Carries 1-based line and column."""

    def __init__(self, message: str, line: int, column: int) -> None:
        super().__init__(f"{message} (line {line}, column {column})")
        self.line = line
        self.column = column


class _Semantic(ValueError):
    """Internal: a semantic problem to be located precisely by the tokenizer.

    ``kind`` is one of ``dupkey``, ``const``, ``overflow`` or ``bigint``;
    ``token`` is the key name or literal text that identifies the occurrence;
    ``occurrence`` selects which matching token (1-based) when kind is dupkey.
    """

    def __init__(self, message: str, kind: str, token: str, occurrence: int = 1):
        super().__init__(message)
        self.message = message
        self.kind = kind
        self.token = token
        self.occurrence = occurrence


def _line_col(text: str, offset: int) -> tuple[int, int]:
    """1-based line and column of a character offset."""
    line = text.count("\n", 0, offset) + 1
    last_nl = text.rfind("\n", 0, offset)
    return line, offset - last_nl


# ---------------------------------------------------------------------------
# A tiny position-tracking tokenizer, used only to locate an error precisely.
# It yields (role, text, offset): role is "key", "string", "number" or
# "literal"; offset is where the token starts.
# ---------------------------------------------------------------------------

def _tokens(text: str) -> Iterator[tuple[str, str, int]]:
    i = 0
    n = len(text)
    # Stack of container types ("{" or "["); expect_key is True when the next
    # string in an object would be a key.
    stack: list[str] = []
    expect_key = False
    while i < n:
        ch = text[i]
        if ch in " \t\r\n":
            i += 1
            continue
        if ch == "{":
            stack.append("{")
            expect_key = True
            i += 1
            continue
        if ch == "[":
            stack.append("[")
            expect_key = False
            i += 1
            continue
        if ch in "}]":
            if stack:
                stack.pop()
            expect_key = stack and stack[-1] == "{"
            i += 1
            continue
        if ch == ":":
            expect_key = False
            i += 1
            continue
        if ch == ",":
            expect_key = bool(stack) and stack[-1] == "{"
            i += 1
            continue
        if ch == '"':
            start = i
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
                i += 1
            raw = text[start:i]
            role = "key" if expect_key else "string"
            yield role, raw, start
            continue
        # number or bare literal (true/false/null/NaN/Infinity/-Infinity)
        start = i
        while i < n and text[i] not in " \t\r\n,}]:":
            i += 1
        word = text[start:i]
        if word and (word[0].isdigit() or word[0] in "+-.") and word not in (
            "Infinity",
            "-Infinity",
            "+Infinity",
        ):
            yield "number", word, start
        else:
            yield "literal", word, start


def _decode_key(raw: str) -> str:
    """Decode a JSON string token (e.g. ``"\\u0070"``) to its Python value."""
    try:
        return json.loads(raw)
    except Exception:
        return raw.strip('"')


def _locate(text: str, sem: _Semantic) -> tuple[int, int]:
    """Find the precise offset of the token a `_Semantic` refers to."""
    if sem.kind == "dupkey":
        count = 0
        for role, raw, offset in _tokens(text):
            if role == "key" and _decode_key(raw) == sem.token:
                count += 1
                if count == sem.occurrence:
                    return _line_col(text, offset)
    elif sem.kind in ("const", "overflow", "bigint"):
        want_number = sem.kind in ("overflow", "bigint")
        for role, raw, offset in _tokens(text):
            if want_number and role == "number" and raw == sem.token:
                return _line_col(text, offset)
            if not want_number and role == "literal" and raw == sem.token:
                return _line_col(text, offset)
    return 1, 1


def _reject_constant(value: str) -> Any:
    raise _Semantic(f"{value} is not allowed", "const", value)


def _reject_bad_number(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise _Semantic(f"{value} overflows to infinity", "overflow", value)
    return number


def _reject_big_int(value: str) -> int:
    digits = len(value.lstrip("+-"))
    if digits > _MAX_INT_DIGITS:
        raise _Semantic(
            f"integer has {digits} digits, too long to convert", "bigint", value
        )
    return int(value)


# Maximum container nesting we will parse (brackets in one file, not network
# size). Deeper than any real chip file, shallow enough to reject pathological
# input deterministically on every platform (the C parser's limit varies).
MAX_DEPTH = 200


def _check_depth(text: str) -> None:
    depth = 0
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

    Rejects ``NaN``/``Infinity``, overflowing numbers, overlong integers and
    duplicate object keys, and raises :class:`JsonParseError` with the real line
    and column of the offending token on any failure.
    """
    _check_depth(text)
    try:
        return json.loads(
            text,
            parse_constant=_reject_constant,
            parse_float=_reject_bad_number,
            parse_int=_reject_big_int,
            object_pairs_hook=_duplicate_key_hook(text),
        )
    except json.JSONDecodeError as exc:
        raise JsonParseError(exc.msg, exc.lineno, exc.colno) from exc
    except _Semantic as exc:
        line, column = _locate(text, exc)
        raise JsonParseError(exc.message, line, column) from exc
    except RecursionError as exc:
        raise JsonParseError("JSON is nested too deeply to parse", 1, 1) from exc
    except ValueError as exc:
        # e.g. CPython's int-string conversion limit, or other value errors.
        raise JsonParseError(str(exc), 1, 1) from exc


def _duplicate_key_hook(text: str):
    """Build an object_pairs_hook that reports duplicates by global occurrence.

    It counts, in document order, how many keys of the same name were seen
    before (including in earlier objects) so the tokenizer can point at the
    exact repeated token.
    """
    global_counts: dict[str, int] = {}

    def hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        local: dict[str, int] = {}
        for key, _ in pairs:
            global_counts[key] = global_counts.get(key, 0) + 1
            local[key] = local.get(key, 0) + 1
            if local[key] == 2:
                raise _Semantic(
                    f"duplicate key {key!r}",
                    "dupkey",
                    key,
                    occurrence=global_counts[key],
                )
        return dict(pairs)

    return hook
