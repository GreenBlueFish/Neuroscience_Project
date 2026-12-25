"""The single-file checker (task 4): E01-E16, E24, E25.

The checker runs over the **plain JSON data** (not the Pydantic model) so one
run reports every problem at once (3.1) and never stops at the first. It never
raises on bad input: whatever JSON it is given, it returns a ``list[Problem]``.

Scope of task 4: E01-E16, E24, E25. E17 (task 5), E18-E23 (task 8) and E26-E28
(task 10) are added by later tasks. In particular, references into an inner chip
(a path containing ``/``) are NOT resolved here — that needs the other file and
belongs to task 8 — so such targets never raise E08.

Design notes:
- One mistake gives one problem. A value that fails its type check (E05) is not
  then range-checked (no spurious E04/E10/E16).
- ``null`` is E05 everywhere except inside ``ext``, the reserved lists
  (``sources``/``readouts``/``tasks``) and plugin settings, which are verbatim.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path
from typing import Any, Optional

from ._json import JsonParseError, parse

CURRENT_FORMAT = 1

# Allowed cell kinds, models, solvers, distributions, rules (E09).
EXCITATORY_KINDS = {"pyramidal", "stellate", "relay_first", "relay_higher"}
INHIBITORY_KINDS = {"pv", "sst", "vip", "reticular", "inhibitory"}
CELL_KINDS = EXCITATORY_KINDS | INHIBITORY_KINDS
SOLVERS = {"auto", "exact", "exponential_euler", "rk2", "rk4", "implicit",
           "dormand_prince"}
CELLS_RULES = {"random", "random_multi", "fixed_in", "fixed_out", "one_to_one",
               "all"}
SYNAPSE_SHAPES = {"exponential", "alpha"}

# Built-in layer order, top down (E15 reachability).
LAYER_ORDER = ["L1", "L23", "L4", "L5", "L6"]


@dataclass
class Problem:
    """One checker problem (3.2): code, file, item path, message, fix."""

    code: str
    file: str
    path: str
    message: str
    fix: str = ""

    def __str__(self) -> str:
        head = f"{self.code}  {self.file}  {self.path}"
        body = f"     {self.message}"
        if self.fix:
            return f"{head}\n{body}\n     {self.fix}"
        return f"{head}\n{body}"


# Allowed field names per object kind (for E03 suggestions and E04/E05).
TOP_FIELDS = [
    "format", "name", "label", "notes", "n", "defaults", "layers",
    "populations", "devices", "chips", "wires", "pins", "run", "references",
    "sources", "readouts", "tasks", "ext",
]
POP_FIELDS = [
    "id", "kind", "layer", "share", "cells", "model", "solver", "parts",
    "dendrite", "start_voltage", "sub",
]
WIRE_FIELDS = [
    "id", "from", "to", "cells", "p", "count", "weight", "delay", "synapse",
    "site", "short_term", "learning", "self", "p_scale", "chips", "sub",
]

# Verbatim subtrees: anything goes, including null and unknown keys.
_VERBATIM_TOP = {"ext", "sources", "readouts", "tasks", "defaults", "run",
                 "references"}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_spread(value: Any) -> bool:
    return isinstance(value, dict) and "dist" in value


class _Checker:
    def __init__(self, file: str) -> None:
        self.file = file
        self.problems: list[Problem] = []

    def add(self, code: str, path: str, message: str, fix: str = "") -> None:
        self.problems.append(Problem(code, self.file, path, message, fix))

    # -- small helpers ------------------------------------------------------

    def unknown_fields(self, obj: dict, allowed: list[str], path: str) -> None:
        for key in obj:
            if key not in allowed:
                near = get_close_matches(key, allowed, n=1)
                fix = f'Did you mean "{near[0]}"?' if near else "Remove it."
                self.add("E03", f"{path}/{key}" if path else key,
                         f'Unknown field "{key}".', fix)

    def need_number(self, obj: dict, key: str, path: str, *,
                    allow_spread: bool = False) -> Optional[str]:
        """Return "ok"/"spread"/None, adding E05 if present but wrong-typed."""
        if key not in obj:
            return None
        value = obj[key]
        if allow_spread and _is_spread(value):
            return "spread"
        if _is_number(value):
            return "number"
        self.add("E05", f"{path}/{key}",
                 f'"{key}" must be a number, got {_typename(value)}.')
        return "bad"

    # -- top level ----------------------------------------------------------

    def check_chip(self, data: Any) -> None:
        if not isinstance(data, dict):
            self.add("E05", "", "A chip file must be a JSON object.")
            return

        self.check_format(data)
        self.unknown_fields(data, TOP_FIELDS, "")

        if "name" in data and not isinstance(data["name"], str):
            self.add("E05", "name", "\"name\" must be text.")
        elif "name" not in data:
            self.add("E04", "name", "\"name\" is needed.")

        n = data.get("n")
        if "n" in data and not _is_int(n):
            self.add("E05", "n", f'"n" must be a whole number, got {_typename(n)}.')
            n = None

        references = data.get("references") if isinstance(
            data.get("references"), dict) else {}

        pops = data.get("populations")
        pop_ids: list[str] = []
        if pops is not None:
            if not isinstance(pops, list):
                self.add("E05", "populations", '"populations" must be a list.')
            else:
                pop_ids = self.check_populations(pops, n)

        wires = data.get("wires")
        if wires is not None:
            if not isinstance(wires, list):
                self.add("E05", "wires", '"wires" must be a list.')
            else:
                self.check_wires(wires, data, pop_ids, references)

    def check_format(self, data: dict) -> None:
        fmt = data.get("format")
        if "format" not in data:
            self.add("E02", "format", "\"format\" is needed.",
                     f"Add \"format\": {CURRENT_FORMAT}.")
            return
        if not _is_int(fmt):
            self.add("E02", "format",
                     f'"format" must be a whole number, got {_typename(fmt)}.')
            return
        if fmt < 1:
            self.add("E02", "format", f"format {fmt} is below 1.")
        elif fmt > CURRENT_FORMAT:
            self.add("E02", "format",
                     f"this file needs format {fmt}; this library understands "
                     f"format {CURRENT_FORMAT}.")

    # -- populations --------------------------------------------------------

    def check_populations(self, pops: list, n: Optional[int]) -> list[str]:
        ids: list[str] = []
        seen: set[str] = set()
        for i, pop in enumerate(pops):
            path = f"populations/{i}"
            if not isinstance(pop, dict):
                self.add("E05", path, "A population must be an object.")
                continue
            self.unknown_fields(pop, POP_FIELDS, path)

            pid = pop.get("id")
            if "id" not in pop:
                self.add("E04", f"{path}/id", '"id" is needed.')
            elif not isinstance(pid, str):
                self.add("E05", f"{path}/id", '"id" must be text.')
            else:
                self.check_id(pid, f"{path}/id")
                if pid in seen:
                    self.add("E07", f"{path}/id",
                             f'Two items share the id "{pid}".')
                seen.add(pid)
                ids.append(pid)

            kind = pop.get("kind")
            if "kind" not in pop:
                self.add("E04", f"{path}/kind", '"kind" is needed.')
            elif not isinstance(kind, str):
                self.add("E05", f"{path}/kind", '"kind" must be text.')
            elif kind not in CELL_KINDS:
                self.add("E09", f"{path}/kind", f'Unknown kind "{kind}".')

            if "layer" not in pop:
                self.add("E04", f"{path}/layer", '"layer" is needed.')
            elif not isinstance(pop["layer"], str):
                self.add("E05", f"{path}/layer", '"layer" must be text.')

            self.check_pop_size(pop, path, n)
            self.check_solver(pop, path)
            self.check_parts(pop, path)

    # share/cells and E12/E13/E14 ------------------------------------------

        return ids

    def check_pop_size(self, pop: dict, path: str, n: Optional[int]) -> None:
        has_share = "share" in pop
        has_cells = "cells" in pop
        # type checks first (one mistake, one problem)
        share_ok = True
        if has_share:
            if not _is_number(pop["share"]):
                self.add("E05", f"{path}/share", '"share" must be a number.')
                share_ok = False
        if has_cells and not _is_int(pop["cells"]):
            self.add("E05", f"{path}/cells", '"cells" must be a whole number.')
            has_cells = False
        if has_share and has_cells:
            self.add("E12", path, "A population has both `share` and `cells`.")
            return
        if not has_share and not has_cells:
            self.add("E12", path, "A population needs `share` or `cells`.")
            return
        if has_share and share_ok and n is None:
            self.add("E13", path, "`share` is used but the chip has no `n`.")
        if has_share and share_ok and _is_number(pop["share"]) and pop["share"] <= 0:
            self.add("E10", f"{path}/share", "`share` must be above 0.")

    def check_solver(self, pop: dict, path: str) -> None:
        if "solver" not in pop:
            return
        solver = pop["solver"]
        if not isinstance(solver, str):
            self.add("E05", f"{path}/solver", '"solver" must be text.')
        elif solver not in SOLVERS:
            self.add("E09", f"{path}/solver", f'Unknown solver "{solver}".')

    def check_parts(self, pop: dict, path: str) -> None:
        if "parts" not in pop:
            return
        parts = pop["parts"]
        if not _is_int(parts):
            self.add("E05", f"{path}/parts", '"parts" must be a whole number.')
            return
        if pop.get("kind") == "pyramidal" and parts < 2:
            self.add("E14", f"{path}/parts",
                     "A pyramidal population needs at least 2 parts.")

    # -- wires --------------------------------------------------------------

    def check_wires(self, wires: list, data: dict, pop_ids: list[str],
                    references: dict) -> None:
        step = _run_step(data)
        device_ids = _device_ids(data)
        pin_ids = _pin_ids(data)
        pop_parts = _pop_parts(data)
        local_ids = set(pop_ids) | device_ids | pin_ids
        seen: set[str] = set()

        for i, wire in enumerate(wires):
            path = f"wires/{i}"
            if not isinstance(wire, dict):
                self.add("E05", path, "A wire must be an object.")
                continue
            self.unknown_fields(wire, WIRE_FIELDS, path)

            wid = wire.get("id")
            if "id" not in wire:
                self.add("E04", f"{path}/id", '"id" is needed.')
            elif not isinstance(wid, str):
                self.add("E05", f"{path}/id", '"id" must be text.')
            else:
                self.check_id(wid, f"{path}/id")
                if wid in seen:
                    self.add("E07", f"{path}/id",
                             f'Two items share the id "{wid}".')
                seen.add(wid)

            from_device = self.check_endpoint(wire, "from", path, local_ids,
                                               device_ids, pin_ids)
            self.check_endpoint(wire, "to", path, local_ids, device_ids, pin_ids)

            self.check_cells_rule(wire, path, from_device)
            self.check_wire_numbers(wire, path, step)
            self.check_weight_source(wire, path, references)
            self.check_site_reach(wire, path, pop_parts)
            self.check_synapse(wire, path)
            self.check_short_term(wire, path)
            self.check_learning(wire, path)

    def check_endpoint(self, wire: dict, key: str, path: str,
                       local_ids: set, device_ids: set, pin_ids: set) -> bool:
        """Check a `from`/`to` endpoint. Returns True if it is a known device."""
        if key not in wire:
            self.add("E04", f"{path}/{key}", f'"{key}" is needed.')
            return False
        value = wire[key]
        if not isinstance(value, str):
            self.add("E05", f"{path}/{key}", f'"{key}" must be text.')
            return False
        # A path into an inner chip is resolved in task 8, not here.
        if "/" in value:
            return False
        if value in device_ids:
            return True
        if value not in local_ids:
            near = get_close_matches(value, sorted(local_ids), n=1)
            fix = f'Did you mean "{near[0]}"?' if near else ""
            self.add("E08", f"{path}/{key}",
                     f'"{value}" does not exist in this chip.', fix)
        return False

    def check_cells_rule(self, wire: dict, path: str, from_device: bool) -> None:
        rule = wire.get("cells", "random")
        if not isinstance(rule, str):
            self.add("E05", f"{path}/cells", '"cells" must be text.')
            return
        if rule not in CELLS_RULES:
            self.add("E09", f"{path}/cells", f'Unknown rule "{rule}".')
            return
        # E16: random/random_multi need p; fixed_* need count. Device wires and
        # wires into a pin legitimately omit p, so E16 does not apply to them.
        if from_device or self._is_pin_target(wire):
            return
        if rule in ("random", "random_multi") and "p" not in wire:
            self.add("E16", path, f"rule `{rule}` needs `p`.")
        if rule in ("fixed_in", "fixed_out") and "count" not in wire:
            self.add("E16", path, f"rule `{rule}` needs `count`.")

    def _is_pin_target(self, wire: dict) -> bool:
        pins = getattr(self, "_pin_set", set())
        return isinstance(wire.get("to"), str) and wire["to"] in pins

    def check_wire_numbers(self, wire: dict, path: str, step: float) -> None:
        # p in [0, 1]
        if self.need_number(wire, "p", path) == "number":
            if not (0 <= wire["p"] <= 1):
                self.add("E10", f"{path}/p", "`p` must be between 0 and 1.")
        self.need_number(wire, "count", path)
        # weight >= 0 (number or spread)
        wkind = self.need_number(wire, "weight", path, allow_spread=True)
        if wkind == "number" and wire["weight"] < 0:
            self.add("E10", f"{path}/weight", "`weight` must be zero or more.")
        elif wkind == "spread":
            self.check_spread(wire["weight"], f"{path}/weight")
        # delay: number or spread, >= one step (E25)
        dkind = self.need_number(wire, "delay", path, allow_spread=True)
        if dkind == "number":
            if wire["delay"] < step:
                self.add("E25", f"{path}/delay",
                         f"delay {wire['delay']} is shorter than one step "
                         f"({step}).")
        elif dkind == "spread":
            self.check_spread(wire["delay"], f"{path}/delay")
        elif "delay" not in wire:
            self.add("E04", f"{path}/delay", "`delay` is needed.")
        if "weight" not in wire:
            self.add("E04", f"{path}/weight", "`weight` is needed.")

    def check_spread(self, spread: dict, path: str) -> None:
        dist = spread.get("dist")
        if dist != "gaussian":
            self.add("E09", f"{path}/dist",
                     f'Unknown distribution "{dist}".')
            return
        allowed = {"dist", "mean", "variance", "min", "max", "source", "data"}
        self.unknown_fields(spread, sorted(allowed), path)
        mean_ok = self.need_number(spread, "mean", path) == "number"
        var_ok = self.need_number(spread, "variance", path) == "number"
        if "mean" not in spread:
            self.add("E04", f"{path}/mean", "`mean` is needed.")
            mean_ok = False
        if "variance" not in spread:
            self.add("E04", f"{path}/variance", "`variance` is needed.")
            var_ok = False
        if var_ok and spread["variance"] < 0:
            self.add("E10", f"{path}/variance", "`variance` must be zero or more.")
            var_ok = False
        mn = spread.get("min")
        mx = spread.get("max")
        if "min" in spread and not _is_number(mn):
            self.add("E05", f"{path}/min", "`min` must be a number.")
            mn = None
        if "max" in spread and not _is_number(mx):
            self.add("E05", f"{path}/max", "`max` must be a number.")
            mx = None
        if mean_ok and var_ok and (mn is not None or mx is not None):
            self.check_range(spread["mean"], spread["variance"], mn, mx, path)

    def check_range(self, mean: float, variance: float, mn, mx, path: str) -> None:
        if mn is not None and mx is not None and mn > mx:
            self.add("E11", path, "range is impossible (min above max).")
            return
        prob = _gaussian_between(mean, variance, mn, mx)
        if prob < 1e-6:
            self.add("E11", path,
                     "almost no draw could land inside the range "
                     f"(chance {prob:.2e}).")

    def _require_number(self, obj: dict, key: str, path: str, *,
                        gt: Optional[float] = None, ge: Optional[float] = None,
                        le: Optional[float] = None) -> None:
        """Require `key` to be a present number within bounds (E04/E05/E10)."""
        if key not in obj:
            self.add("E04", f"{path}/{key}", f"`{key}` is needed.")
            return
        value = obj[key]
        if not _is_number(value):
            self.add("E05", f"{path}/{key}", f"`{key}` must be a number.")
            return
        if gt is not None and not value > gt:
            self.add("E10", f"{path}/{key}", f"`{key}` must be above {gt}.")
        if ge is not None and not value >= ge:
            self.add("E10", f"{path}/{key}", f"`{key}` must be {ge} or more.")
        if le is not None and not value <= le:
            self.add("E10", f"{path}/{key}", f"`{key}` must be at most {le}.")

    def check_synapse(self, wire: dict, path: str) -> None:
        syn = wire.get("synapse")
        if syn is None:
            return
        p = f"{path}/synapse"
        if not isinstance(syn, dict):
            self.add("E05", p, "`synapse` must be an object.")
            return
        self.unknown_fields(syn, ["shape", "tau"], p)
        shape = syn.get("shape")
        if "shape" not in syn:
            self.add("E04", f"{p}/shape", "`shape` is needed.")
        elif shape not in SYNAPSE_SHAPES:
            self.add("E09", f"{p}/shape", f'Unknown synapse shape "{shape}".')
        self._require_number(syn, "tau", p, gt=0)

    def check_short_term(self, wire: dict, path: str) -> None:
        st = wire.get("short_term")
        if st is None or st == "none":
            return
        p = f"{path}/short_term"
        if not isinstance(st, dict):
            self.add("E05", p, '`short_term` must be an object or "none".')
            return
        if st.get("rule") != "depress_facilitate":
            self.add("E09", f"{p}/rule",
                     f'Unknown short_term rule "{st.get("rule")}".')
            return
        self.unknown_fields(
            st, ["rule", "U", "tau_recover", "tau_facilitate"], p)
        self._require_number(st, "U", p, gt=0, le=1)
        self._require_number(st, "tau_recover", p, gt=0)
        self._require_number(st, "tau_facilitate", p, ge=0)

    def check_learning(self, wire: dict, path: str) -> None:
        ln = wire.get("learning")
        if ln is None or ln == "none":
            return
        p = f"{path}/learning"
        if not isinstance(ln, dict):
            self.add("E05", p, '`learning` must be an object or "none".')
            return
        rule = ln.get("rule")
        if isinstance(rule, str) and rule.startswith("plugin:"):
            return  # plugin settings kept without checking
        if rule != "stdp":
            self.add("E09", f"{p}/rule", f'Unknown learning rule "{rule}".')
            return
        self.unknown_fields(
            ln, ["rule", "a_plus", "a_minus", "tau_plus", "tau_minus", "w_max"],
            p)
        self._require_number(ln, "a_plus", p, ge=0)
        self._require_number(ln, "a_minus", p, ge=0)
        self._require_number(ln, "tau_plus", p, gt=0)
        self._require_number(ln, "tau_minus", p, gt=0)
        self._require_number(ln, "w_max", p, ge=0)

    def check_weight_source(self, wire: dict, path: str, references: dict) -> None:
        weight = wire.get("weight")
        if not _is_spread(weight):
            return
        source = weight.get("source")
        if isinstance(source, str) and source not in ("estimate", "user"):
            if source not in references:
                self.add("E24", f"{path}/weight/source",
                         f'`source` "{source}" is not in `references`.')

    def check_site_reach(self, wire: dict, path: str, pop_parts: dict) -> None:
        site = wire.get("site")
        if site is None or site == "soma":
            return
        if not isinstance(site, dict):
            self.add("E05", f"{path}/site", "`site` must be `soma` or an object.")
            return
        target = wire.get("to")
        if not isinstance(target, str) or "/" in target:
            return
        parts = pop_parts.get(target)
        if parts is None:
            return  # target not a known population (E08 already handled)
        if ("layer" in site or "distance" in site) and parts < 2:
            self.add("E15", f"{path}/site",
                     "wire targets a dendrite on a one-part cell.")

    # -- ids ---------------------------------------------------------------

    def check_id(self, value: str, path: str) -> None:
        if not value:
            self.add("E06", path, "An id cannot be empty.")
            return
        for ch in value:
            if not (ch.isascii() and (ch.isalnum() or ch in "_-.")):
                self.add("E06", path,
                         f'Id "{value}" has a character that is not allowed: '
                         f'"{ch}".')
                return


def _typename(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "a true/false"
    if isinstance(value, str):
        return "text"
    if isinstance(value, (int, float)):
        return "a number"
    if isinstance(value, list):
        return "a list"
    if isinstance(value, dict):
        return "an object"
    return type(value).__name__


def _run_step(data: dict) -> float:
    run = data.get("run")
    if isinstance(run, dict) and _is_number(run.get("step")):
        return float(run["step"])
    return 0.1


def _device_ids(data: dict) -> set:
    out = set()
    devices = data.get("devices")
    if isinstance(devices, list):
        for d in devices:
            if isinstance(d, dict) and isinstance(d.get("id"), str):
                out.add(d["id"])
    return out


def _pin_ids(data: dict) -> set:
    out = set()
    pins = data.get("pins")
    if isinstance(pins, list):
        for p in pins:
            if isinstance(p, dict) and isinstance(p.get("id"), str):
                out.add(p["id"])
    return out


def _pop_parts(data: dict) -> dict:
    """Map population id -> its parts (default 2 for pyramidal else 1)."""
    out: dict[str, int] = {}
    pops = data.get("populations")
    if isinstance(pops, list):
        for pop in pops:
            if not isinstance(pop, dict) or not isinstance(pop.get("id"), str):
                continue
            parts = pop.get("parts")
            if not _is_int(parts):
                parts = 2 if pop.get("kind") == "pyramidal" else 1
            out[pop["id"]] = parts
    return out


def _phi(z: float) -> float:
    """Standard normal CDF via erfc, accurate in the tails (4.4)."""
    return 0.5 * math.erfc(-z / math.sqrt(2))


def _gaussian_between(mean: float, variance: float, mn, mx) -> float:
    if variance == 0:
        inside = True
        if mn is not None and mean < mn:
            inside = False
        if mx is not None and mean > mx:
            inside = False
        return 1.0 if inside else 0.0
    sigma = math.sqrt(variance)
    zmin = (mn - mean) / sigma if mn is not None else -math.inf
    zmax = (mx - mean) / sigma if mx is not None else math.inf
    # Mirror so both bounds are on the lower side when both are above the mean,
    # keeping small tail probabilities accurate.
    if zmin > 0 and zmax > 0:
        zmin, zmax = -zmax, -zmin
    hi = _phi(zmax) if zmax != math.inf else 1.0
    lo = _phi(zmin) if zmin != -math.inf else 0.0
    return max(0.0, hi - lo)


def check(path: str | Path) -> list[Problem]:
    """Check one chip file and return every problem (never raises)."""
    path = Path(path)
    file = path.name
    try:
        raw = path.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            return [Problem("E01", file, "", "file starts with a UTF-8 BOM.",
                            "Save it as UTF-8 without a BOM.")]
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [Problem("E01", file, "", f"cannot read the file: {exc}.")]

    try:
        data = parse(text)
    except JsonParseError as exc:
        return [Problem("E01", file, "", str(exc), "Fix the JSON syntax.")]

    return check_data(data, file)


def check_data(data: Any, file: str = "") -> list[Problem]:
    """Check already-parsed plain JSON data. Used by `io.read` (never raises)."""
    checker = _Checker(file)
    # Make pin ids available to the cells-rule check.
    checker._pin_set = _pin_ids(data) if isinstance(data, dict) else set()
    try:
        checker.check_chip(data)
    except Exception as exc:  # never crash on odd input (Hypothesis)
        return [Problem("E01", file, "",
                        f"the checker could not read this file: {exc}.")]
    return checker.problems
