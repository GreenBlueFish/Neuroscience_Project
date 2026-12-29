"""Reading and saving. Nothing in a project folder is ever run or imported."""

import json
import math
import os
import re
import tempfile
from pathlib import Path

from .errors import ChipError, Problem
from .fields import CHIP

FORMAT = 1
UPGRADES = {}       # old format number -> function that returns the next format


def read(path, allow_problems=False):
    """Read a chip file into plain dicts and lists.

    Raises ChipError listing every problem. With `allow_problems`, unfinished work
    opens too, and only a file that is not readable at all is refused.
    """
    from .network import check          # network.py uses load() below

    chip = load(path)
    problems = [] if allow_problems else check(path, chip)
    if problems:
        raise ChipError(problems)
    return chip


def save(chip, path):
    """Write a chip file. The old file stays whole if anything goes wrong."""
    if not isinstance(chip, dict):
        raise TypeError("a chip is a dict")
    _write(CHIP.order(chip), path)


def blank(name):
    """A new chip with empty layers and the six standard pins."""
    layers = [{"id": "L1"},
              {"id": "L23", "label": "L2/3", "mode": "together",
               "sublayers": [{"id": "L2", "share": 1}, {"id": "L3", "share": 2}]},
              {"id": "L4"}, {"id": "L5"}, {"id": "L6"}]
    pins = [{"id": f"{key}_in", "label": label, "dir": "in", "lands": []}
            for key, label in (("sensory", "Sensory in"), ("lateral", "Lateral in"),
                               ("top_down", "Top-down in"))]
    pins += [{"id": f"{key}_out", "label": f"{label} out", "dir": "out"}
             for key, label in (("l23", "L2/3"), ("l5", "L5"), ("l6", "L6"))]
    return {"format": FORMAT, "name": name, "layers": layers, "populations": [], "wires": [],
            "pins": pins}


def layout_path(chip_path):
    path = Path(chip_path)
    return path.with_name(path.name.removesuffix(".json").removesuffix(".col") + ".layout.json")


DRAWING = ("positions", "bends", "heights", "colors", "labels", "watch", "run")      # what a layout file holds


def read_canvas(chip_path):
    """Everything about how a chip is drawn. No file means an empty drawing.

    `positions` is {id: [x, y]}, `bends` is {wire: [[x, y], ...]} for wires shaped
    by hand, `heights` is {layer: height} for layers taller than usual, `colors` is
    {item: colour name} for parts and wires given a colour, `labels` is {probe: the name it is
    shown with}, and `watch` is how the app shows a run, as {setting: value}. `run` is what was
    done in the latest run, for repeating it.
    """
    path = layout_path(chip_path)
    data = load(path) if path.exists() else {}
    canvas = {key: data.get(key, {}) for key in DRAWING}
    number = lambda v: type(v) in (int, float)
    point = lambda v: isinstance(v, list) and len(v) == 2 and all(map(number, v))
    line = lambda v: isinstance(v, list) and all(map(point, v))
    for key, fits, words in (("positions", point, "Each position must be [x, y]."),
                             ("bends", line, "Each wire needs a list of [x, y] points."),
                             ("heights", number, "Each height must be a number."),
                             ("colors", lambda v: isinstance(v, str), "Each colour must be a name."),
                             ("labels", lambda v: isinstance(v, str), "Each name must be text."),
                             ("watch", lambda v: True, "These must be settings by name."),
                             ("run", lambda v: True, "This must hold a run.")):
        if not isinstance(canvas[key], dict) or not all(map(fits, canvas[key].values())):
            raise ChipError([Problem("E05", str(path), key, words)])
    return canvas


def save_canvas(canvas, chip_path):
    """Write what `read_canvas` gives. Empty tables are left out, except for positions."""
    extra = {key: canvas[key] for key in DRAWING[1:] if canvas.get(key)}
    _write({"format": FORMAT, "positions": canvas.get("positions", {})} | extra, layout_path(chip_path))


def read_layout(chip_path):
    """Where each item sits on the canvas, as {id: [x, y]}. No file means no positions."""
    return read_canvas(chip_path)["positions"]


def save_layout(positions, chip_path):
    save_canvas({"positions": positions}, chip_path)


def _write(data, path):
    path = Path(path)
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    handle, temporary = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=path.parent)
    try:
        with open(handle, "wb") as file:
            file.write(text.encode("utf-8"))
            file.flush()
            os.fsync(file.fileno())     # on the disk before it takes the old name
        if os.name == "posix":          # temporary files start out private
            os.chmod(temporary, path.stat().st_mode if path.exists() else 0o644)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def load(path):
    """Read one JSON file of a known format. Its contents are not checked yet."""
    def fail(code, where, message, fix=""):
        raise ChipError([Problem(code, str(path), where, message, fix)])

    raw = Path(path).read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        fail("E01", "", "The file starts with a byte order mark.", "Save it as UTF-8 without BOM.")
    try:
        data = parse(raw.decode("utf-8"))
    except UnicodeDecodeError:
        fail("E01", "", "The file is not UTF-8 text.", "Save it as UTF-8.")
    except RecursionError:
        fail("E01", "", "The brackets are nested too deeply to read.")
    except json.JSONDecodeError as error:
        fail("E01", f"line {error.lineno}, column {error.colno}", error.msg)

    return to_current(data, path)


def to_current(data, path):
    """Upgrade an older format in memory, or say why the format cannot be read."""
    def fail(code, where, message, fix=""):
        raise ChipError([Problem(code, str(path), where, message, fix)])

    if not isinstance(data, dict):
        fail("E05", "", "The file must hold one JSON object.")
    if "format" not in data:
        fail("E02", "format", '"format" is missing.', f'Add "format": {FORMAT}.')
    if type(data["format"]) is not int:
        fail("E05", "format", '"format" must be a whole number.')
    while data["format"] in UPGRADES:
        data = UPGRADES[data["format"]](data)
    if data["format"] != FORMAT:
        fail("E02", "format", f"This file needs format {data['format']}, and this version of "
             f"colfile reads format {FORMAT}.")
    return data


# -- JSON, without the things Python's own reader lets through -----------------

_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[{}\[\]:,]|[^\s{}\[\]:,"]+')


def parse(text):
    """Like json.loads, but refuses repeated fields and numbers that cannot be stored."""
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError
        return dict(pairs)

    def finite(word):
        if not math.isfinite(float(word)):
            raise ValueError
        return float(word)

    try:
        return json.loads(text, object_pairs_hook=unique, parse_float=finite, parse_constant=finite)
    except json.JSONDecodeError:
        raise
    except ValueError:
        message, position = _find_fault(text)
        raise json.JSONDecodeError(message, text, position) from None


def _find_fault(text):
    """Go through the text again to say exactly where it goes wrong."""
    open_fields = []                    # the field names seen in each open bracket
    tokens = list(_TOKEN.finditer(text))
    for token, following in zip(tokens, tokens[1:] + [None]):
        word = token.group()
        if word in "{[":
            open_fields.append(set())
        elif word in "}]":
            open_fields.pop()
        elif word[0] == '"':
            if following and following.group() == ":":
                name = json.loads(word)
                if name in open_fields[-1]:
                    return f'"{name}" is written twice in one object', token.start()
                open_fields[-1].add(name)
        elif word not in (":", ",", "true", "false", "null"):
            try:
                good = math.isfinite(float(word)) and (not word.lstrip("-").isdigit() or int(word) is not None)
            except (ValueError, OverflowError):
                good = False
            if not good:
                return f"{word[:20]} is not a number that can be stored", token.start()
    return "This is not valid JSON", 0
