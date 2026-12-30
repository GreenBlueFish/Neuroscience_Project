"""Works out what should be on the canvas for a chip, and where. No window code here.

`build` turns the open file into bands, parts and lines. Parts with no saved position
are laid out by layer. y grows downwards, and the first band starts at y = 0.
"""

import math
import os
from dataclasses import dataclass, field

from colfile import fields as F
from colfile.io import load
from colfile.network import COPY

THALAMUS = "thalamus"
DEVICES = tuple(F.DEVICE.kinds)
USUAL = {"L1": "L1", "L23": "L2/3", "L4": "L4", "L5": "L5", "L6": "L6"}
SHORT = {"pyramidal": "exc", "stellate": "exc", "relay_first": "relay_first",
         "relay_higher": "relay_higher", "reticular": "trn", "inhibitory": "inh"}
HEIGHT, L1_HEIGHT = 120, 64
STANDARD_HEIGHT = L1_HEIGHT + 5 * HEIGHT        # a new column: five bands and the thalamus
BODY, STEM, NAME = 21, 22, 17                   # half the body, the stem, and the name below it
ROW, GAP = 104, 150                             # spacing used when the app places parts
CHIP_WIDTH, PIN_ROW, CHIP_HEAD = 184, 26, 40
TAG_WIDTH, TAG_HEIGHT = 104, 24


@dataclass(frozen=True)
class Band:
    id: str             # the layer or sublayer
    label: str
    top: float
    height: float
    layer: str          # the layer a cell dropped here belongs to
    part: str = ""      # the sublayer, when the layer is split
    first: bool = True  # carries the Split or Join button

    @property
    def bottom(self):
        return self.top + self.height


@dataclass(frozen=True)
class Part:
    key: str            # its id, or population@sublayer when its layer is split
    id: str
    group: str          # cell, device, chip or pin
    kind: str
    label: str
    x: float
    y: float
    band: str = ""
    stem: bool = False
    parts: int = 1
    placed: bool = True         # False when the app chose the position
    pins: tuple = ()            # for a chip: (id, label, direction, kind of source)
    detail: str = ""
    missing: bool = False

    @property
    def rect(self):
        """Left, top, right, bottom, with the stem and the name."""
        if self.group == "chip":
            h = chip_height(self) / 2
            return self.x - CHIP_WIDTH / 2, self.y - h, self.x + CHIP_WIDTH / 2, self.y + h
        if self.group == "pin":
            return (self.x - TAG_WIDTH / 2, self.y - TAG_HEIGHT / 2,
                    self.x + TAG_WIDTH / 2, self.y + TAG_HEIGHT / 2)
        up = BODY + (STEM if self.stem else 0)
        half = BODY + (9 if self.kind in ("sst", "vip", "inhibitory", "reticular") else 3)
        return self.x - half, self.y - up, self.x + half, self.y + BODY + NAME


def chip_height(part):
    rows = max(sum(p[2] == "in" for p in part.pins), sum(p[2] == "out" for p in part.pins), 1)
    return CHIP_HEAD + rows * PIN_ROW + 6


def pin_spot(part, pin):
    """Where a chip's pin is, and which way it faces."""
    rows = {"in": 0, "out": 0}
    for name, _, direction, _ in part.pins:
        if name == pin:
            side = -1 if direction == "in" else 1
            y = part.y - chip_height(part) / 2 + CHIP_HEAD + (rows[direction] + 0.5) * PIN_ROW
            return part.x + side * CHIP_WIDTH / 2, y, side
        rows[direction] += 1
    return None


@dataclass(frozen=True)
class Line:
    key: str            # also the name its bends are saved under
    id: str             # the item it belongs to
    kind: str           # wire, record, play, land or out
    a: str              # part keys
    b: str
    a_pin: str = ""
    b_pin: str = ""
    site: object = "soma"
    excites: bool = True
    paused: bool = False
    learning: bool = False
    index: int = 0      # the entry in a pin's lands or a recorder's on


@dataclass
class View:
    bands: list = field(default_factory=list)
    parts: dict = field(default_factory=dict)
    lines: dict = field(default_factory=dict)

    def band_at(self, y):
        """The band at a height, or the nearest one."""
        for band in self.bands:
            if y < band.bottom:
                return band
        return self.bands[-1] if self.bands else None

    def band(self, name):
        return next((b for b in self.bands if b.id == name), None)


# -- reading the file, which may be unfinished -----------------------------------

def items(chip, kind):
    """The usable items of one kind. A broken file can hold anything."""
    found = chip.get(kind)
    return [v for v in found if isinstance(v, dict) and isinstance(v.get("id"), str)] \
        if isinstance(found, list) else []


def layers_of(chip):
    return {layer["id"]: layer for layer in items(chip, "layers")}


def sublayers_of(layer):
    return items(layer or {}, "sublayers")


def is_apart(layer):
    return bool(layer) and layer.get("mode") == "apart" and len(sublayers_of(layer)) > 1


def number(value, default=0):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else default


def part_share(population, sub):
    """A sublayer's share of one population: its own, or the layer's."""
    own = population.get("sub")
    own = own.get(sub["id"]) if isinstance(own, dict) else None
    share = own.get("share") if isinstance(own, dict) else None
    return number(sub.get("share") if share is None else share)


def shown_parts(population, layer):
    """The sublayers a population shows in. One with no cells is hidden."""
    subs = sublayers_of(layer)
    return [s["id"] for s in subs if part_share(population, s) > 0] or [s["id"] for s in subs]


def bands_of(chip):
    """(id, label, layer, sublayer, first) for every band, from top to bottom."""
    layers = layers_of(chip)
    used = [p["layer"] for p in items(chip, "populations") if isinstance(p.get("layer"), str)]
    named = [*layers, *used]
    cortex = [name for name in named if name != THALAMUS]
    order = list(USUAL) if cortex else []
    order += [name for name in dict.fromkeys(cortex) if name not in USUAL]
    if items(chip, "chips"):        # boxes stay next to the thalamus, with loose cells below both
        order.insert(0, THALAMUS)
    elif named:
        order.append(THALAMUS)
    out = []
    for name in order:
        layer = layers.get(name, {})
        label = layer.get("label") if isinstance(layer.get("label"), str) else None
        if is_apart(layer):
            out += [(s["id"], s.get("label", s["id"]), name, s["id"], i == 0)
                    for i, s in enumerate(sublayers_of(layer))]
        else:
            out.append((name, label or USUAL.get(name, "Thalamus" if name == THALAMUS else name),
                        name, "", True))
    return out


def usual_height(name):
    return L1_HEIGHT if name == "L1" else HEIGHT


class Library:
    """What the boxes need to know about other chip files. Read again when a file changes."""

    def __init__(self):
        self.known = {}

    def pins(self, folder, use):
        """((id, label, direction, kind of source), ...), or None when the file is not usable."""
        chip = self._chip(os.path.join(folder, *use.split("/"))) if isinstance(use, str) else None
        if chip is None:
            return None
        here = os.path.dirname(os.path.join(folder, *use.split("/")))
        return tuple((p["id"], p.get("label", p["id"]), p.get("dir", "in"), self._source(here, chip, p))
                     for p in items(chip, "pins"))

    def _chip(self, path):
        try:
            info = os.stat(path)
            stamp = info.st_mtime_ns, info.st_size
            if self.known.get(path, (None,))[0] != stamp:
                self.known[path] = stamp, load(path)
            return self.known[path][1]
        except Exception:           # missing or broken: the box says so
            return None

    def _source(self, folder, chip, pin, depth=0):
        ref = pin.get("from")
        if not isinstance(ref, str) or depth > 50:
            return ""
        box, slash, rest = ref.partition("/")
        if not slash:
            base = ref.partition("@")[0]
            return next((p.get("kind", "") for p in items(chip, "populations") if p["id"] == base), "")
        use = next((c.get("use") for c in items(chip, "chips") if c["id"] == COPY.sub("", box)), None)
        if not isinstance(use, str):
            return ""
        path = os.path.join(folder, *use.split("/"))
        inner = self._chip(path)
        found = next((p for p in items(inner or {}, "pins") if p["id"] == rest), None)
        return self._source(os.path.dirname(path), inner, found, depth + 1) if found else ""


# -- building the view -----------------------------------------------------------

def build(state, folder=".", library=None):
    chip = state["chip"]
    positions, heights = state["positions"], state["heights"]
    library = library or Library()
    layers = layers_of(chip)
    view = View()

    cells, rows = {}, {}
    defaults = chip.get("defaults") if isinstance(chip.get("defaults"), dict) else {}
    usual = defaults.get("population") if isinstance(defaults.get("population"), dict) else {}
    for p in items(chip, "populations"):
        name, layer = p["id"], p.get("layer")
        if not isinstance(layer, str):
            continue
        kind = p.get("kind") if isinstance(p.get("kind"), str) else "inhibitory"
        count = number(p.get("parts", usual.get("parts")), 2 if kind == "pyramidal" else 1)
        for sub in shown_parts(p, layers[layer]) if is_apart(layers.get(layer)) else [""]:
            key = f"{name}@{sub}" if sub else name
            cells[key] = dict(key=key, id=name, group="cell", kind=kind, label=name,
                              band=sub or layer, stem=count > 1, parts=int(count))
            if key not in positions:
                rows.setdefault(sub or layer, []).append(key)

    # A busy column gets more room between its cells, for the wires.
    gap = GAP + min(110, round(14 * len(items(chip, "wires")) / max(len(cells), 1)))
    # Bands first, tall enough for the parts that still need a place.
    top = 0.0
    for name, label, layer, sub, first in bands_of(chip):
        need = rows.get(name, [])
        across = max(5, math.ceil(math.sqrt(3 * len(need))))
        deep = math.ceil(len(need) / across)
        taken = [positions[k] for k, c in cells.items() if c["band"] == name and k in positions]
        height = max(number(heights.get(name), usual_height(name)),
                     deep * ROW + 16 if not taken else 0)
        for i, key in enumerate(need):
            # A little further right in each layer, so dendrites do not hide each other.
            x = (i % across) * gap + 60 + 26 * len(view.bands)
            y = top + 64 + (i // across) * ROW
            while any(abs(x - tx) < 90 and abs(y - ty) < 80 for tx, ty in taken):
                x += gap
            taken.append((x, y))
            view.parts[key] = Part(x=x, y=y, placed=False, **cells[key])
        view.bands.append(Band(name, str(label), top, height, layer, sub, first))
        top += height
    for key, cell in cells.items():
        if key in positions:
            view.parts[key] = Part(x=positions[key][0], y=positions[key][1], **cell)
    view.parts = {key: view.parts[key] for key in cells if key in view.parts}

    _add_chips(view, chip, positions, folder, library)
    _add_sides(view, chip, positions, state["labels"])
    _add_lines(view, chip, layers)
    return view


def _add_chips(view, chip, positions, folder, library):
    boxes = items(chip, "chips")
    waiting = [c for c in boxes if c["id"] not in positions]
    across = max(3, math.ceil(math.sqrt(len(waiting))))
    drawn = {}
    for c in boxes:
        pins = library.pins(folder, c.get("use"))
        use = c.get("use") if isinstance(c.get("use"), str) else ""
        array = c.get("array")
        copies = math.prod(int(number(v, 1)) for v in array) if isinstance(array, list) else 1
        drawn[c["id"]] = dict(
            key=c["id"], id=c["id"], group="chip", kind="chip",
            label=c["id"] + (f"  \u00d7{copies}" if copies > 1 else ""), pins=pins or (),
            detail=use.rpartition("/")[2].removesuffix(".json").removesuffix(".col"), missing=pins is None)
    y = -90.0
    for start in range(0, len(waiting), across):
        row = waiting[start:start + across]
        tall = max(chip_height(Part(x=0, y=0, **drawn[c["id"]])) for c in row)
        for i, c in enumerate(row):
            view.parts[c["id"]] = Part(x=60 + i * 330, y=y - tall / 2, placed=False, **drawn[c["id"]])
        y -= tall + 90
    for c in boxes:
        if c["id"] in positions:
            x, at = positions[c["id"]]
            view.parts[c["id"]] = Part(x=x, y=at, **drawn[c["id"]])


HOME = {"top_down": "L1", "lateral": "L23", "sensory": "L4", "l23": "L23", "l5": "L5", "l6": "L6"}


def _add_sides(view, chip, positions, labels):
    """Devices on the left, input pins left of them, and output pins on the right."""
    cells = [p for p in view.parts.values() if p.group == "cell"]
    right = max([p.x for p in cells], default=0) + 230
    reach, free = {}, max((b.bottom for b in view.bands), default=0) + 40
    for w in items(chip, "wires"):
        if isinstance(w.get("from"), str) and isinstance(w.get("to"), str):
            reach.setdefault(w["from"], w["to"])

    def height_of(ref):
        base = ref.partition("/")[0] if isinstance(ref, str) else ""
        part = view.parts.get(base) or next((p for p in cells if p.id == base.partition("@")[0]), None)
        return part.y if part else None

    wanted = {}
    for d in items(chip, "devices"):
        on = d.get("on")
        ref = reach.get(d["id"]) or (on[0] if isinstance(on, list) and on else on)
        side = "watch" if d.get("kind") in ("recorder", "probe") else "drive"
        wanted.setdefault((side, height_of(ref)), []).append(
            dict(key=d["id"], id=d["id"], group="device", kind=str(d.get("kind")), label=labels.get(d["id"], d["id"])))
    for p in items(chip, "pins"):
        lands, way = p.get("lands"), p.get("dir", "in")
        ref = p.get("from") if way == "out" else lands[0].get("on") \
            if isinstance(lands, list) and lands and isinstance(lands[0], dict) else None
        at = height_of(ref)
        if at is None:
            band = view.band(HOME.get(p["id"].removesuffix("_in").removesuffix("_out"), ""))
            at = band.top + min(band.height / 2, 60) if band else None
        wanted.setdefault((way, at), []).append(
            dict(key=p["id"], id=p["id"], group="pin", kind=way, label=str(p.get("label", p["id"]))))
    crowded = any(k not in positions for (side, _), v in wanted.items() if side == "drive" for k in [v[0]["key"]])
    where = {"drive": -150, "watch": right - 60, "in": -330 if crowded else -200, "out": max(right + 110, 640)}
    for (side, at), group in wanted.items():
        step = 34 if side in ("in", "out") else 62
        for i, data in enumerate(group):
            if data["key"] in positions:
                x, y = positions[data["key"]]
                view.parts[data["key"]] = Part(x=x, y=y, **data)
                continue
            if at is None:
                y, free = free, free + step
            else:
                y = at + (i - (len(group) - 1) / 2) * step
            view.parts[data["key"]] = Part(x=where[side], y=y, placed=False, **data)


def ends_of(view, ref):
    """The parts a name in the file stands for, as (key, pin, paused)."""
    if not isinstance(ref, str):
        return []
    first, slash, rest = ref.partition("/")
    if slash:
        box = view.parts.get(COPY.sub("", first))
        if not box or box.group != "chip":
            return []
        return [(box.key, rest if any(p[0] == rest for p in box.pins) else "", False)]
    if ref in view.parts:
        return [(ref, "", False)]
    base, at, _ = ref.partition("@")
    if at:
        return [(base, "", True)] if base in view.parts else []
    return [(key, "", False) for key in view.whole.get(base, ())]


def _add_lines(view, chip, layers):
    whole = {}
    for part in view.parts.values():
        if part.key != part.id:
            whole.setdefault(part.id, []).append(part.key)
    view.whole = whole
    kinds = {p.key: p.kind for p in view.parts.values()}

    def excites(key, pin):
        kind = kinds[key]
        if pin:
            kind = next((p[3] for p in view.parts[key].pins if p[0] == pin), "")
        return kind not in F.INHIBITS

    def add(item, kind, a_ref, b_ref, name, index=0, site="soma", learning=False):
        sources, targets = ends_of(view, a_ref), ends_of(view, b_ref)
        for a, a_pin, a_off in sources:
            for b, b_pin, b_off in targets:
                forks = len(sources) > 1 or len(targets) > 1
                tail = f"@{a.partition('@')[2] or '*'}>{b.partition('@')[2] or '*'}" if forks else ""
                key = name + tail
                while key in view.lines:
                    key += "+"
                view.lines[key] = Line(
                    key, item["id"], kind, a, b, a_pin, b_pin, site, excites(a, a_pin),
                    kind == "wire" and (a_off or b_off), learning, index)

    defaults = chip.get("defaults") if isinstance(chip.get("defaults"), dict) else {}
    usual = defaults.get("wire") if isinstance(defaults.get("wire"), dict) else {}
    for w in items(chip, "wires"):
        add(w, "wire", w.get("from"), w.get("to"), w["id"], site=w.get("site", usual.get("site", "soma")),
            learning=isinstance(w.get("learning", usual.get("learning")), dict))
    for d in items(chip, "devices"):
        on = d.get("on")
        for i, ref in enumerate(on if isinstance(on, list) else [on] if on else []):
            if d.get("kind") == "patterns":
                add(d, "play", d["id"], ref, f"{d['id']}>{ref}", i)
            else:
                add(d, "record", ref, d["id"], f"{ref}>{d['id']}", i)
    for p in items(chip, "pins"):
        if p.get("dir", "in") == "out":
            add(p, "out", p.get("from"), p["id"], f"{p['id']}<from")
        elif isinstance(p.get("lands"), list):
            for i, land in enumerate(p["lands"]):
                if isinstance(land, dict):
                    add(p, "land", p["id"], land.get("on"), f"{p['id']}>{land.get('on')}", i,
                        land.get("site", "soma"))
