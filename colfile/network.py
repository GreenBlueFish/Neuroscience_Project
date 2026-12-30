"""Checking and flattening.

Both need the whole network worked out, so they share one pass. `check` returns
what that pass complained about, and `flatten` returns the network it built.
"""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import fields as F
from .errors import ChipError, Problem, did_you_mean
from .fields import BAD
from .io import load, to_current
from .sizes import split_sizes
from .spread import chance_in_range

ITEMS = ("populations", "devices", "chips", "wires", "pins")
COPY = re.compile(r"\[(\d+(?:,\d+)*)\]$")       # the [3,4] in sheet[3,4]


def check(path, chip=None):
    """Every problem in a chip file and the chips inside it, as a list.

    Pass `chip` to check unsaved edits as if they were in that file.
    """
    return Network(path, chip).problems


def flatten(path, chip=None):
    """One network with no chips or pins left. Raises ChipError if anything is wrong."""
    network = Network(path, chip)
    if network.problems:
        raise ChipError(network.problems)
    if network.arrays:
        raise NotImplementedError(f"{network.arrays[0]} is an array of chips. "
                                  "Arrays can be saved now, and run from stage 6.")
    return network.flat()


class Log:
    """Adds problems for one file, and drops exact repeats."""

    def __init__(self, problems, file, references=None, prefix=""):
        self.problems, self.file, self.prefix = problems, file, prefix
        self.references = references

    def __call__(self, code, path, message, fix=""):
        self.problems[Problem(code, self.file, self.prefix + path, message, fix)] = None

    def at(self, prefix):
        return Log(self.problems, self.file, self.references, self.prefix + prefix)


@dataclass
class File:
    """One chip file, read and checked against the tables once."""
    path: str
    chip: dict
    log: Log
    items: dict = field(default_factory=dict)       # id -> (list name, item)
    layers: dict = field(default_factory=dict)      # id -> layer
    unsure: bool = False                            # a list of items could not be read


@dataclass
class Node:
    """One placed chip. The same file can be placed many times."""
    path: str                   # such as area/col1, or "" for the opened chip
    file: File
    parent: "Node | None"
    n: object
    overrides: list             # (at, changes, log), innermost chip first
    population_defaults: dict
    wire_defaults: dict
    log: Log
    full_n: object = None       # the size this column stands for
    calm: object = False        # give each cell as many inputs as at that size
    children: dict = field(default_factory=dict)
    populations: dict = field(default_factory=dict)
    layers: dict = field(default_factory=dict)
    changes: dict = field(default_factory=dict)     # item id -> changes, innermost first

    def full(self, item_id):
        return f"{self.path}/{item_id}" if self.path else item_id


@dataclass
class Population:
    path: str
    layer: object
    sublayers: list
    apart: bool
    settings: dict
    cells: int | None = None
    start: int = 0
    times: float = 1            # how many times over its cells connect, in a calmed column
    parts: list = field(default_factory=list)       # one Part for each sublayer when apart


@dataclass
class Part:
    name: str
    settings: dict
    own: list                   # settings this part changed, which use its own seeds
    start: int = 0
    cells: int | None = None


@dataclass(frozen=True)
class End:
    """Where a wire starts or stops: a device, a population or one part of it."""
    path: str
    population: object = None
    part: str | None = None


# -- merging -------------------------------------------------------------------

def merge(old, new):
    """`new` on top of `old`, field by field. Spreads are replaced whole."""
    if not isinstance(old, dict) or not isinstance(new, dict) or F.is_spread(old) or F.is_spread(new):
        return new
    if any(tag in new and new[tag] != old.get(tag) for tag in ("name", "shape", "rule")):
        return new              # another model or rule, so the old settings do not fit
    out = dict(old)
    for key, value in new.items():
        if key == "share":      # share and cells replace each other
            out.pop("cells", None)
        elif key == "cells" and "share" in out:
            out.pop("share")
        out[key] = value if key == "site" else merge(out.get(key), value)
    if "share" in new and "cells" in new:
        out["share"] = new["share"]
    return out


def setting_names(change):
    """The settings named in a change, such as threshold or length."""
    names = []
    for key, value in change.items():
        if key in ("model", "dendrite") and isinstance(value, dict):
            names += [name for name in value if name != "name"]
        elif key != "share":
            names.append(key)
    return names


class Network:
    def __init__(self, path, chip=None):
        self._problems = {}         # a dict keeps the order and drops repeats
        self.files = {}
        self.nodes = []
        self.arrays = []
        self.notes = []
        self.devices = []
        self.wires = []
        self.run = dict(F.RUN_DEFAULTS)
        file = self._open(path, chip)
        if file:
            self.run |= file.chip.get("run", {}) if file.chip.get("run") is not BAD else {}
            self._place(file)
            self._size_populations()
            for node in self.nodes:
                self._add_devices(node)
                self._check_pins(node)
                self._add_wires(node)

    @property
    def problems(self):
        return list(self._problems)

    # -- files -----------------------------------------------------------------

    def _open(self, path, chip=None):
        key = os.path.normcase(os.path.realpath(path))
        if key in self.files:
            return self.files[key]
        self.files[key] = None
        try:
            data = load(path) if chip is None else to_current(chip, path)
        except ChipError as error:
            self._problems |= dict.fromkeys(error.problems)
            return None
        references = data.get("references", {})
        log = Log(self._problems, str(path), references if isinstance(references, dict) else None)
        clean = F.CHIP.check(data, "", log)
        if clean is BAD:
            return None
        file = File(key, clean, log)
        for kind in ITEMS:
            raw = data.get(kind, [])
            file.unsure |= not isinstance(raw, list)
            for i, item in enumerate(raw if isinstance(raw, list) else []):
                self._name(file, kind, item, clean[kind][i], i, file.items)
        layers = clean.get("layers", [])
        names = {}
        for i, layer in enumerate([] if layers is BAD else layers):
            self._name(file, "layers", data["layers"][i], layer, i, names)
            if layer is not BAD:
                if isinstance(layer.get("id"), str):
                    file.layers.setdefault(layer["id"], layer)
                sublayers = layer.get("sublayers", [])
                for j, sub in enumerate([] if sublayers is BAD else sublayers):
                    self._name(file, f"layers/{layer.get('id')}/sublayers",
                               data["layers"][i]["sublayers"][j], sub, j, names)
        self.files[key] = file
        return file

    @staticmethod
    def _name(file, kind, raw, item, i, names):
        name = raw.get("id") if isinstance(raw, dict) else None
        if not isinstance(name, str):
            file.unsure = True
        elif name in names:
            file.log("E07", f"{kind}/{i}/id", f'"{name}" is already used in this chip.')
        else:
            names[name] = (kind, item)

    # -- chips inside chips ----------------------------------------------------

    def _place(self, file):
        """Open every chip, each one before the chips inside it. No recursion."""
        waiting = [(file, "", None, None, [])]
        while waiting:
            file, path, parent, ref, overrides = waiting.pop()
            changed = parent and (overrides or "n" in ref)
            root = self.nodes[0] if self.nodes else None
            log = root.log.at(f"{path}/") if changed else file.log
            above = parent or Node("", file, None, None, [], F.POPULATION_DEFAULTS, F.WIRE_DEFAULTS, log)
            own = file.chip.get("defaults", {})
            own = {} if own is BAD else {k: v for k, v in own.items() if v is not BAD}
            # A box decides for itself first, then the column's own file, then what is around it.
            said = {"calm": parent.calm if parent else False} | file.chip | (ref or {})
            node = Node(path, file, parent, said.get("n"), overrides,
                        merge(merge(above.population_defaults, {"dendrite": own.get("dendrite", {})}),
                              own.get("population", {})),
                        merge(above.wire_defaults, own.get("wire", {})), log,
                        said.get("full_n"), said["calm"])
            self.nodes.append(node)
            if parent:
                parent.children[path.rpartition("/")[2]] = node
            inner = self._apply_overrides(node)
            self._read_layers(node)
            for name, (kind, chip) in reversed(file.items.items()):
                if kind == "chips" and chip is not BAD:
                    placed = self._find_chip(node, name, chip, inner.get(name, []))
                    if placed:
                        waiting.append(placed)

    def _apply_overrides(self, node):
        """Sort overrides into the ones for this chip and the ones for chips inside it."""
        inner = {}
        for at, changes, log in node.overrides:
            kind, name = "layers", at.removeprefix("layers/")
            if name == at:
                first, slash, rest = at.partition("/")
                child = COPY.sub("", first)
                if slash and node.file.items.get(child, ("",))[0] == "chips":
                    inner.setdefault(child, []).append((rest, changes, log))
                    continue
                kind = node.file.items.get(name, ("",))[0]
            elif name not in node.file.layers:
                kind = ""
            if not kind or kind == "pins":
                known = [*node.file.items, *(f"layers/{layer}" for layer in node.file.layers)]
                log("E08", "/at", f'There is no "{at}" to change.', did_you_mean(at, known))
                continue
            changes = F.OVERRIDE[kind].check(changes, "/set", log)
            if changes is not BAD:
                key = f"layers/{name}" if kind == "layers" else name
                node.changes.setdefault(key, []).append(changes)
        return inner

    def _read_layers(self, node):
        for name, layer in node.file.layers.items():
            for change in node.changes.get(f"layers/{name}", []):
                layer = layer | change
            node.layers[name] = layer
            sublayers = layer.get("sublayers", [])
            if layer.get("mode") == "apart" and sublayers is not BAD and len(sublayers) < 2:
                node.log("E26", f"layers/{name}", "A layer that is apart needs at least two sublayers.")

    def _find_chip(self, node, name, ref, overrides):
        where = f"chips/{name}"
        for change in node.changes.get(name, []):
            ref = ref | change
        if "array" in ref:
            self.arrays.append(node.full(name))
        use = ref["use"]
        if use is BAD:
            return None
        folder = os.path.dirname(node.file.path)
        path = os.path.join(folder, *use.split("/"))
        if "\\" in use or os.path.isabs(use) or not os.path.isfile(path):
            node.file.log("E22", f"{where}/use", f'There is no file "{use}".',
                          "Write the path from this file's folder, with /.")
            return None
        key = os.path.normcase(os.path.realpath(path))
        loop, above = [], node
        while above:
            loop.append(Path(above.file.path).name)
            if above.file.path == key:
                chain = " > ".join([*reversed(loop), loop[-1]])
                node.file.log("E23", f"{where}/use", f"This chip contains itself: {chain}.")
                return None
            above = above.parent
        file = self._open(Path(os.path.relpath(path)) if _same_drive(path) else path)
        if not file:
            return None
        own = ref.get("overrides", [])
        own = [(change["at"], change["set"], node.file.log.at(f"{where}/overrides/{i}"))
               for i, change in enumerate([] if own is BAD else own)
               if change is not BAD and BAD not in (change["at"], change["set"])]
        return file, node.full(name), node, ref, own + overrides

    # -- populations -----------------------------------------------------------

    def _size_populations(self):
        start = 0
        for node in self.nodes:
            shares = []
            for name, (kind, item) in node.file.items.items():
                if kind == "populations" and item is not BAD:
                    population = self._read_population(node, name, item)
                    node.populations[name] = population
                    cells = population.settings.get("cells")
                    population.cells = None if cells is BAD else cells
                    if "share" in population.settings:
                        shares.append(population)
            sizes = [p.settings["share"] for p in shares]
            if shares and node.n is None:
                node.log("E13", "n", '"share" is used, but the chip has no n.', 'Add "n".')
            elif shares and node.n is not BAD and BAD not in sizes:
                for population, cells in zip(shares, split_sizes(node.n, sizes)):
                    population.cells = cells
            self._calm(node, shares)
            for name, population in node.populations.items():
                population.start = start
                start += population.cells or 0
                self._divide_cells(node, name, population)

    @staticmethod
    def _calm(node, shares):
        """In a calmed column, find how many times over each cell connects.

        Only groups that shrink with the column count. Those are the ones with a share, or when
        there are none, every group outside the thalamus.
        """
        if node.calm is not True or node.full_n in (None, BAD) or node.n is BAD:
            return
        small = shares or [p for p in node.populations.values() if p.layer != "thalamus"]
        size = node.n if shares else sum(p.cells or 0 for p in small)
        if size and size < node.full_n:
            for population in small:
                population.times = node.full_n / size

    def _read_population(self, node, name, item):
        where, log = f"populations/{name}", node.log
        changes = [item, *node.changes.get(name, [])]
        settings = self._settings(node, changes)
        for key in ("kind", "layer"):
            if key not in settings:
                log("E04", f"{where}/{key}", f'"{key}" is needed.')
        if ("share" in settings) == ("cells" in settings):
            both = "both share and cells" if "share" in settings else "neither share nor cells"
            log("E12", where, f"This population has {both}.", "Give exactly one of them.")
        self._check_cell(settings, where, log)

        layer_name = settings.get("layer")
        layer = node.layers.get(layer_name, {}) if isinstance(layer_name, str) else {}
        sublayers = layer.get("sublayers", [])
        names = [BAD] if sublayers is BAD else [BAD if s is BAD else s["id"] for s in sublayers]
        sublayers = [s for s in _good(sublayers) if s["id"] is not BAD]
        population = Population(node.full(name), layer_name, names,
                                layer.get("mode") == "apart" and len(sublayers) > 1, settings)
        for change in changes:
            sub = change.get("sub", {})
            for key in () if sub is BAD or layer_name is BAD else sub:
                if not _has(names, key):
                    log("E08", f"{where}/sub/{key}", f'Layer "{layer_name}" has no sublayer "{key}".',
                        did_you_mean(key, names))
        if population.apart:
            for sublayer in sublayers:
                own = []
                part = self._settings(node, changes, sublayer["id"], own)
                part.setdefault("sub_share", sublayer["share"])
                if "parts" in own:
                    self._check_cell(part, f"{where}/sub/{sublayer['id']}", log)
                else:
                    part["parts"] = settings["parts"]
                population.parts.append(Part(sublayer["id"], part, own))
        return population

    @staticmethod
    def _settings(node, changes, part=None, own=None):
        """Work out settings: defaults, then the item and its sub, then overrides."""
        out = node.population_defaults
        for change in changes:
            whole = {k: v for k, v in change.items() if k != "sub"}
            out = merge(out, whole)
            sub = change.get("sub", {})
            if part and sub is not BAD and sub.get(part) not in (None, BAD):
                mine = dict(sub[part])
                share = mine.pop("share", None)
                out = merge(out, mine)
                if share is not None:
                    out["sub_share"] = share
                own[:] = [name for name in own if name not in setting_names(whole)]
                own += [name for name in setting_names(mine) if name not in own]
            elif part:
                own[:] = [name for name in own if name not in setting_names(whole)]
        out = dict(out)
        out.setdefault("parts", 2 if out.get("kind") == "pyramidal" else 1)
        return out

    @staticmethod
    def _check_cell(settings, where, log):
        if settings.get("kind") == "pyramidal" and settings["parts"] is not BAD and settings["parts"] < 2:
            log("E14", f"{where}/parts", "A pyramidal cell needs at least 2 parts.")
            settings["parts"] = BAD
        model = settings["model"]
        name = model.get("name") if isinstance(model, dict) else None
        if name in F.MODEL_DEFAULTS:
            known = F.MODEL.kinds[name].fields
            for key in model:
                if key not in known:
                    log("E03", f"{where}/model/{key}", f'The model "{name}" has no "{key}".',
                        did_you_mean(key, known))

    def _divide_cells(self, node, name, population):
        shares = [part.settings["sub_share"] for part in population.parts]
        if not shares or BAD in shares:
            return
        if not sum(shares):
            node.log("E28", f"populations/{name}", "Every sublayer has a share of 0.",
                     "Give at least one sublayer a share above 0.")
        elif population.cells is not None:
            start = population.start
            for part, cells in zip(population.parts, split_sizes(population.cells, shares, 0)):
                part.start, part.cells = start, cells
                start += cells

    # -- finding what a name means ---------------------------------------------

    def _find(self, node, name, where, log, pins=True, deep=False):
        """Returns (kind, node, id, part), or None after reporting why not.

        `deep` lets recorders look at populations inside other chips.
        """
        if name is BAD:
            return None
        here, rest = node, name
        while "/" in rest:
            first, _, rest = rest.partition("/")
            chip = COPY.sub("", first)
            kind, ref = here.file.items.get(chip, ("", None))
            if kind != "chips":
                if not here.file.unsure:
                    known = [k for k, v in here.file.items.items() if v[0] == "chips"]
                    log("E08", where, f'There is no chip "{first}".', did_you_mean(first, known))
                return None
            if chip not in here.children:
                return None             # its file has a problem, which is reported already
            if chip != first and not _in_array(first, ref.get("array")):
                log("E08", where, f'"{first}" is outside the array.')
                return None
            here = here.children[chip]
            if not deep and "/" in rest:
                log("E19", where, f'"{name}" reaches past a pin into a chip.', "Use a pin of the chip.")
                return None
        base, at, part = rest.partition("@")
        kind, item = here.file.items.get(base, ("", None))
        if item is BAD:
            return None
        if kind == "populations":
            if here is not node and not deep:
                log("E19", where, f'"{name}" is inside a chip.', "Use a pin of the chip.")
                return None
            population = here.populations[base]
            if at and not _has(population.sublayers, part):
                if population.layer is not BAD:
                    log("E08", where, f'"{base}" has no part called "{part}".',
                        did_you_mean(part, population.sublayers))
                return None
            return kind, here, base, part or None
        wanted = ("devices", "pins") if pins else ()
        if kind in wanted and not at and not (kind == "devices" and here is not node):
            return kind, here, base, None
        if not here.file.unsure:
            known = [k for k, v in here.file.items.items() if v[0] in ("populations", *wanted)]
            place = "this chip" if here is node else f'"{name.rpartition("/")[0]}"'
            what = f'"{rest}" is one of the {kind}, which cannot be used here.' if kind else \
                f'"{rest}" does not exist in {place}.'
            log("E08", where, what, did_you_mean(rest, known))
        return None

    def _whole_if_together(self, population, part, what):
        """A pin or recorder that names a part uses the whole layer while it is together."""
        if part and not population.apart:
            self.note(f"{what} uses all of {population.path}, because its layer is together")
            return None
        return part

    def note(self, text):
        if text not in self.notes:
            self.notes.append(text)

    # -- devices and pins ------------------------------------------------------

    def _add_devices(self, node):
        for name, (kind, item) in node.file.items.items():
            if kind != "devices" or item is BAD:
                continue
            for change in node.changes.get(name, []):
                item = merge(item, change)
            where, on = f"devices/{name}", item.get("on")
            if item["kind"] == "stimulator" and item["pattern"] == "spikes" and item["size"] is not BAD:
                F.NOT_NEGATIVE.check(item["size"], f"{where}/size", node.log)     # a rate in Hz
            targets = on if isinstance(on, list) else [on] if isinstance(on, str) else []
            paths = []
            for i, target in enumerate(targets):
                spot = f"{where}/on/{i}" if isinstance(on, list) else f"{where}/on"
                found = self._find(node, target, spot, node.log, pins=False, deep=True)
                if not found:
                    continue
                population = found[1].populations[found[2]]
                part = self._whole_if_together(population, found[3], node.full(name))
                paths.append(_part_path(population, part))
                cells = next((p.cells for p in population.parts if p.name == part), population.cells)
                cell = item.get("cell", 0)
                if item["kind"] == "patterns":
                    self._check_play(node, item["play"], cells, f"{where}/play", target)
                if cells is not None and cell is not BAD and cell >= cells:
                    node.log("E10", f"{where}/cell", f"{target} has {cells} cells, counted from 0.")
            flat = {"path": node.full(name)} | {k: v for k, v in item.items() if k != "id"}
            if targets:
                flat["on"] = paths if isinstance(on, list) else "".join(paths)
            self.devices.append(flat)

    @staticmethod
    def _check_play(node, play, cells, where, target):
        """Are there enough cells, and does a round end before the next one starts?"""
        if play is BAD or BAD in play.values():
            return
        need, unit = play.get("cells", 1), "cells"
        if play["kind"] == "patterns" and play["shared"] != "chance":
            common = int(play["cells"] * play["shared"] + 0.5)
            need, unit = common + play["count"] * (play["cells"] - common), "cells for this many patterns"
        if cells is not None and need > cells:
            node.log("E10", f"{where}/cells", f"This needs {need} {unit}, and {target} has {cells}.",
                     'Let them share more, or set shared to "chance".' if need > play.get("cells", 1) else "")
        for key in ("takes", "spread"):
            if play.get(key, 0) > play["every"]:
                node.log("E10", f"{where}/{key}", f'"{key}" is longer than the {play["every"]:g} ms until the next round.')

    def _check_pins(self, node):
        for name, (kind, pin) in node.file.items.items():
            if kind != "pins" or pin is BAD:
                continue
            where = f"pins/{name}"
            if pin["dir"] == "out":
                if "from" in pin:
                    found = self._find(node, pin["from"], f"{where}/from", node.log)
                    self._check_pin_end(node, found, "out", f"{where}/from")
                continue
            lands = pin.get("lands", [])
            for i, land in enumerate([] if lands is BAD else lands):
                if land is BAD:
                    continue
                spot = f"{where}/lands/{i}"
                found = self._find(node, land["on"], f"{spot}/on", node.log)
                self._check_pin_end(node, found, "in", f"{spot}/on")
                if found and found[0] == "pins":
                    self._refuse(node, land, ("p", "site"), spot, "the inner pin sets it")
                elif found and "p" not in land:
                    node.log("E04", f"{spot}/p", '"p" is needed.')
                if found and found[0] == "populations":
                    population = node.populations[found[2]]
                    self._check_site(node, land.get("site", "soma"), population, found[3], f"{spot}/site")
                    self._check_sub(node, land.get("sub"), None, population, f"{spot}/sub")

    def _check_pin_end(self, node, found, direction, where):
        if not found or found[0] == "populations":
            return
        kind, owner, name, _ = found
        if kind == "devices" or owner is node:
            node.log("E08", where, f'"{name}" is not a population or a pin of an inner chip.')
        elif owner.file.items[name][1]["dir"] != direction:
            node.log("E18", where, f'"{name}" is not an {direction}put pin.')

    @staticmethod
    def _refuse(node, item, keys, where, why):
        for key in keys:
            if key in item:
                node.log("E20", f"{where}/{key}", f'Leave out "{key}", because {why}.')

    def _landings(self, node, name):
        """Every population an input pin reaches, through pins of inner chips too."""
        found, waiting = [], [(node, name)]
        while waiting:
            here, target = waiting.pop()
            if isinstance(target, dict):
                spot = self._find(here, target["on"], "", _silent)
                if not spot:
                    continue
                if spot[0] == "populations":
                    population = here.populations[spot[2]]
                    part = self._whole_if_together(population, spot[3], "A landing")
                    found.append((End(_part_path(population, part), population, part), target))
                    continue
                if spot[0] != "pins" or spot[1] is here:
                    continue
                here, target = spot[1], spot[2]
            pin = here.file.items[target][1]
            lands = pin.get("lands", []) if pin["dir"] == "in" else []
            lands = [] if lands is BAD else lands
            if not lands:
                self.note(f"{here.full(target)} lands nowhere yet")
            waiting += [(here, land) for land in reversed(lands) if land is not BAD]
        return found

    def _pin_source(self, node, name):
        """The population behind an output pin, or None if the pin is unfinished."""
        while True:
            pin = node.file.items[name][1]
            if "from" not in pin:
                self.note(f"{node.full(name)} comes from nowhere yet")
                return None
            spot = self._find(node, pin["from"], "", _silent)
            if not spot:
                return None
            if spot[0] == "populations":
                population = node.populations[spot[2]]
                part = self._whole_if_together(population, spot[3], node.full(name))
                return End(_part_path(population, part), population, part)
            if spot[0] != "pins" or spot[1] is node or spot[1].file.items[spot[2]][1]["dir"] != "out":
                return None
            node, name = spot[1], spot[2]

    # -- wires -----------------------------------------------------------------

    def _add_wires(self, node):
        for name, (kind, item) in node.file.items.items():
            if kind == "wires" and item is not BAD:
                self._add_wire(node, name, [item, *node.changes.get(name, [])])

    def _add_wire(self, node, name, changes):
        where, log = f"wires/{name}", node.log
        written = {}                    # what the wire says itself, without defaults
        for change in changes:
            written = written | change
        start = self._find(node, written["from"], f"{where}/from", log)
        stop = self._find(node, written["to"], f"{where}/to", log)
        from_device = bool(start) and start[0] == "devices"
        to_pin = bool(stop) and stop[0] == "pins"

        if from_device and node.file.items[start[2]][1]["kind"] not in ("background", "stimulator"):
            log("E08", f"{where}/from", f'"{start[2]}" only records, so no wire can start there.')
            start = None
        if stop and stop[0] == "devices":
            log("E08", f"{where}/to", f'"{stop[2]}" is a device, so no wire can end there.')
            stop = None
        for end, found, wrong, words in (("from", start, "in", "out of an input"),
                                         ("to", stop, "out", "into an output")):
            if found and found[0] == "pins" and found[1].file.items[found[2]][1]["dir"] == wrong:
                log("E18", f"{where}/{end}", f"This wire goes {words} pin.")
                start, stop = (None, stop) if end == "from" else (start, None)

        wire = merge(node.wire_defaults, written)
        for key in ("weight", "delay"):
            if key not in wire:
                log("E04", f"{where}/{key}", f'"{key}" is needed.')
        self._check_delay(node, wire, f"{where}/delay")
        rule = wire["cells"]
        if from_device:
            self._refuse(node, written, ("cells", "p"), where, "a device reaches every cell")
            self._refuse(node, {key: value for key, value in written.items() if value != "none"},
                         ("learning", "short_term"), where, "a device has no cells that fire")
        elif start and stop:
            need = {"random": "p", "random_multi": "p", "fixed_in": "count", "fixed_out": "count"}.get(
                rule if isinstance(rule, str) else "")
            if need and need not in wire and not (to_pin and need == "p"):
                log("E16", where, f'The rule "{rule}" needs "{need}".')
        if to_pin:
            self._refuse(node, written, ("p", "site"), where, "the pin sets it")
        elif stop and "p_scale" in written:
            log("E03", f"{where}/p_scale", '"p_scale" only works on a wire into a pin.', "Remove it.")
        if rule == "random_multi" and wire.get("p") == 1:
            log("E10", f"{where}/p", '"random_multi" needs a p below 1.')
        if rule == "one_to_one" and "sub" in written:
            log("E27", f"{where}/sub", "A one_to_one wire cannot be split between sublayers.")
            return
        if not start or not stop:
            return

        source = self._pin_source(start[1], start[2]) if start[0] == "pins" else \
            End(node.full(start[2])) if from_device else self._wire_end(node, start, name)
        targets = self._landings(stop[1], stop[2]) if to_pin else \
            [(self._wire_end(node, stop, name), None)]
        if source is None:
            return
        for i, (target, landing) in enumerate(targets):
            if target:
                path = node.full(name) + (f":{i}" if to_pin else "")
                self._add_projection(node, where, path, source, target, landing, changes)

    def _wire_end(self, node, found, name):
        population, part = node.populations[found[2]], found[3]
        if part and not population.apart:
            self.note(f"{node.full(name)} is paused, because it names {found[2]}@{part} "
                      "and that layer is together")
            return None
        return End(_part_path(population, part), population, part)

    def _add_projection(self, node, where, path, source, target, landing, changes):
        """One wire from one place to another, divided if it has `sub` and a layer is apart."""
        layers = [dict(landing, sub=landing.get("sub"))] if landing else []
        last_sub = max((i for i, c in enumerate(changes) if "sub" in c), default=-1)
        layers += [dict(c, sub=c.get("sub") if i == last_sub else None) for i, c in enumerate(changes)]
        subs = [layer["sub"] for layer in layers if layer["sub"] not in (None, BAD)]
        if last_sub >= 0:
            self._check_sub(node, changes[last_sub]["sub"], source.population, target.population,
                            f"{where}/sub")

        def pieces(end):
            whole = end.population and end.population.apart and not end.part
            return end.population.parts if subs and whole else [None]

        sources, targets = pieces(source), pieces(target)
        divided = sources != [None] or targets != [None]
        for i, a in enumerate(sources):
            for j, b in enumerate(targets):
                wire, zero = node.wire_defaults, {}
                for layer in layers:
                    change = {k: v for k, v in layer.items() if k not in ("sub", "on", "id", "from", "to")}
                    count = change.get("count", BAD)
                    if divided and count is not BAD:
                        change["count"] = self._share_count(count, wire | change, sources, targets, i, j)
                    wire = merge(wire, change)
                    zero = {k: v for k, v in zero.items() if k not in change}
                    for entry in layer["sub"] or () if divided and layer["sub"] is not BAD else ():
                        if entry is not BAD and _fits(entry, a, source) and _fits(entry, b, target, "to"):
                            wire = merge(wire, {k: v for k, v in entry.items() if k not in ("from", "to")})
                            zero |= {k: entry[k] == 0 for k in ("p", "count") if k in entry}
                if any(zero.values()):
                    continue
                new = {"path": path, "from": source.path, "to": target.path} | wire
                if divided:
                    new["path"] += f"@{a.name if a else '*'}>{b.name if b else '*'}"
                    new["from"] = f"{source.path}@{a.name}" if a else source.path
                    new["to"] = f"{target.path}@{b.name}" if b else target.path
                self._finish_wire(node, where, new, source, target, b.name if b else target.part, landing)

    @staticmethod
    def _share_count(count, wire, sources, targets, i, j):
        ends, k = {"fixed_in": (sources, i), "fixed_out": (targets, j)}.get(wire["cells"], ([None], 0))
        if ends == [None] or None in (sizes := [part.cells for part in ends]) or not sum(sizes):
            return count
        return split_sizes(count, sizes, 0)[k]

    def _finish_wire(self, node, where, wire, source, target, part, landing):
        log = node.log
        scale = wire.pop("p_scale", 1)
        if source.population is None:   # a device reaches every cell
            for key in ("p", "count", "self"):
                wire.pop(key, None)
            wire |= {"cells": "all", "learning": "none", "short_term": "none"}
        elif landing and BAD not in (scale, wire.get("p")) and scale != 1:
            wire["p"] = wire.get("p", 0) * scale
            if wire["p"] > 1:
                log("E21", f"{where}/p_scale", "This pushes p above 1 on at least one landing.")
        if source.population and source.population.times > 1:
            if wire["cells"] == "random_multi":
                wire["times"] = source.population.times
            elif wire["cells"] == "random" and wire.get("p", BAD) is not BAD:
                wire["p"] = min(1, wire["p"] * source.population.times)     # one per pair at most
        self._check_delay(node, wire, f"{where}/delay")
        if not landing:
            self._check_site(node, wire["site"], target.population, part, f"{where}/site")
        site = wire["site"]
        if isinstance(site, dict) and "layer" in site:
            wire["site"] = {"layer": self._shown_layer(node, site["layer"])}
        if wire["cells"] == "one_to_one":
            sizes = [_cells(end) for end in (source, target)]
            if source.path == target.path and wire["self"] is False:
                log("E16", where, 'one_to_one onto the same cells needs "self": true.')
            elif None not in sizes and sizes[0] != sizes[1]:
                log("E17", where, f"one_to_one needs equal sizes, not {sizes[0]} and {sizes[1]}.")
        self.wires.append(wire)

    def _check_delay(self, node, wire, where):
        delay, step = wire.get("delay", BAD), self.run.get("step", BAD)
        if BAD in (delay, step):
            return
        if isinstance(delay, dict):
            draw = [delay.get(key) for key in ("mean", "variance", "min", "max")]
            if BAD in draw or chance_in_range(*draw) < 1e-6:
                return                  # E11 has already reported this one
            draw[2] = step if draw[2] is None else max(step, draw[2])
            too_short = chance_in_range(*draw) < 1e-6
        else:
            too_short = delay < step
        if too_short:
            node.log("E25", where, f"This delay is always shorter than one time step, {step} ms.")

    def _check_site(self, node, site, population, part, where):
        """Can a dendrite of this population reach that layer?"""
        if site == "soma" or site is BAD or population is None or BAD in site.values():
            return
        settings = next((p.settings for p in population.parts if p.name == part), population.settings)
        if settings["parts"] is not BAD and settings["parts"] < 2:
            node.log("E15", where, "This cell has one part, so it has no dendrite.",
                     "Set parts to 2 or more, or use the soma.")
            return
        if "layer" not in site or population.layer is BAD:
            return
        name = self._shown_layer(node, site["layer"])
        if not any(name in place.values() for place in self._reaches(node, population, part)):
            node.log("E15", where, f'A dendrite from {population.layer} cannot reach {site["layer"]}.',
                     "It reaches its own layer and the ones above it.")

    @staticmethod
    def _reaches(node, population, part=None):
        """The layers a dendrite passes through, from the cell's own layer up."""
        home = population.layer
        above = F.LAYER_ORDER[:F.LAYER_ORDER.index(home)] if home in F.LAYER_ORDER else ()
        places = []
        for name in (home, *reversed(above)):
            layer = node.layers.get(name, {})
            names = [s["id"] for s in _good(layer.get("sublayers"))] if layer.get("mode") == "apart" else []
            if name == home and part in names:
                names = names[:names.index(part) + 1]
            places += [{"layer": name, "sublayer": sub} for sub in reversed(names)] or [{"layer": name}]
        return places

    @staticmethod
    def _shown_layer(node, name):
        """L2 means all of L23 while that layer is together."""
        for layer in node.layers.values():
            if layer.get("mode") != "apart" and name in [s["id"] for s in _good(layer.get("sublayers"))]:
                return layer["id"]
        return name

    @staticmethod
    def _check_sub(node, sub, source, target, where):
        for i, entry in enumerate(_good(sub, keep_places=True)):
            if entry is BAD:
                continue
            if "from" not in entry and "to" not in entry:
                node.log("E04", f"{where}/{i}", 'Name a sublayer with "from" or "to".')
            for key, population in (("from", source), ("to", target)):
                name = entry.get(key, BAD)
                if name is not BAD and population and population.layer is not BAD:
                    if not _has(population.sublayers, name):
                        node.log("E08", f"{where}/{i}/{key}",
                                 f'"{population.path}" has no part called "{name}".',
                                 did_you_mean(name, population.sublayers))

    # -- results ---------------------------------------------------------------

    def flat(self):
        """The whole network as plain lists. Only for a network with no problems."""
        groups, populations = [], []
        for node in self.nodes:
            for population in node.populations.values():
                place = {"path": population.path, "start": population.start, "cells": population.cells}
                if population.times > 1:
                    place["times"] = population.times
                groups.append(place)
                for part in population.parts:
                    populations.append(_flat_population(
                        f"{population.path}@{part.name}", population, part, part.settings,
                        self._reaches(node, population, part.name)) | {"own_seeds": part.own})
                if not population.parts:
                    populations.append(_flat_population(population.path, population, population,
                                                        population.settings,
                                                        self._reaches(node, population)))
        return {"flat_format": 1, "run": self.run, "groups": groups, "populations": populations,
                "devices": self.devices, "wires": self.wires}


def _flat_population(path, population, place, settings, reaches):
    model = dict(settings["model"])
    model = {"name": model["name"]} | F.MODEL_DEFAULTS.get(model["name"], {}) | model
    # A resting voltage with a spread is drawn once for each cell, so point to that draw.
    resting = model.get(F.RESTING.get(model["name"]), "resting")
    resting = "resting" if isinstance(resting, dict) else resting
    out = {"path": path, "group": population.path, "start": place.start, "cells": place.cells,
           "kind": settings["kind"], "effect": "excites" if settings["kind"] in F.EXCITES else "inhibits",
           "layer": settings["layer"], "model": model, "solver": settings["solver"],
           "parts": settings["parts"]}
    if settings["parts"] > 1:
        out["dendrite"] = {"rest": resting} | settings["dendrite"]
        out["reaches"] = reaches
    out["start_voltage"] = settings.get("start_voltage", resting)
    if settings.get("adaptive_threshold", "none") != "none":
        out["adaptive_threshold"] = settings["adaptive_threshold"]
    return out


# -- small helpers -------------------------------------------------------------

def _silent(*_):
    pass


def _good(items, keep_places=False):
    if items is None or items is BAD:
        return []
    return items if keep_places else [item for item in items if item is not BAD]


def _has(sublayers, name):
    """Is there such a sublayer? Yes if one of them could not be read, to be safe."""
    return name in sublayers or BAD in sublayers


def _part_path(population, part):
    return f"{population.path}@{part}" if part else population.path


def _cells(end):
    return next((p.cells for p in end.population.parts if p.name == end.part), end.population.cells)


def _fits(entry, piece, end, key="from"):
    """Does this `sub` entry talk about this piece of the wire?"""
    return key not in entry or entry[key] == (piece.name if piece else end.part)


def _in_array(name, array):
    if array is BAD:
        return True
    place = [int(i) for i in COPY.search(name)[1].split(",")]
    return array is not None and len(place) == len(array) and all(i < n for i, n in zip(place, array))


def _same_drive(path):
    return os.path.splitdrive(os.path.abspath(path))[0] == os.path.splitdrive(os.getcwd())[0]
