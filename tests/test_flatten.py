"""What the flat network holds, for nested chips and split layers."""

import json
import sys
from pathlib import Path

import pytest

from colfile import check, flatten, read, save
from colfile.network import Network

EXAMPLES = Path(__file__).parent.parent / "examples"
SPLIT = {"id": "L23", "mode": "apart", "sublayers": [{"id": "L2", "share": 1}, {"id": "L3", "share": 2}]}


def flat(chip):
    return flatten(EXAMPLES / "test.col.json", {"format": 1, "name": "x"} | chip)


def by_path(items):
    return {item["path"]: item for item in items}


def pop(id, cells=10, kind="pyramidal", layer="L23", **more):
    return {"id": id, "kind": kind, "layer": layer, "cells": cells} | more


def wire(start="a", stop="a", **more):
    return {"id": "w", "from": start, "to": stop, "p": 0.5, "weight": 1, "delay": 1} | more


def test_built_in_defaults_are_filled_in():
    one = flat({"populations": [pop("a")], "wires": [wire()]})
    a, w = one["populations"][0], one["wires"][0]
    assert one["run"] == {"step": 0.1, "seed": 0}
    assert (a["effect"], a["parts"], a["start_voltage"], a["model"]["C"]) == ("excites", 2, -65, 250)
    assert (a["dendrite"]["rest"], a["dendrite"]["coupling"]) == (-65, "auto")
    assert (w["cells"], w["site"], w["self"], w["synapse"]["tau"]) == ("random", "soma", False, 0.5)


def test_which_value_wins():
    def threshold(mean):
        return {"model": {"threshold": mean}}
    outer = {"defaults": {"population": {"model": {"C": 300, "tau_m": 7}}},
             "chips": [{"id": "c", "use": "pd14.col.json", "n": 100,
                        "overrides": [{"at": "L5.exc", "set": threshold(-45)}]},
                       {"id": "d", "use": "pd14.col.json", "n": 100}]}
    cells = by_path(flat(outer)["populations"])
    assert cells["c/L5.exc"]["model"]["threshold"] == -45
    assert cells["d/L5.exc"]["model"]["threshold"] == -50       # 6.3: only that copy changes
    assert cells["c/L5.exc"]["model"]["tau_m"] == 10            # the inner chip's defaults win


def test_outermost_override_wins(tmp_path):
    def put(name, **chip):
        (tmp_path / f"{name}.col.json").write_text(json.dumps({"format": 1, "name": name} | chip))
    put("in", populations=[pop("a", 1)])
    put("mid", chips=[{"id": "i", "use": "in.col.json", "overrides": [{"at": "a", "set": {"cells": 2, "parts": 3}}]}])
    put("top", chips=[{"id": "m", "use": "mid.col.json", "overrides": [{"at": "i/a", "set": {"cells": 4}}]}])
    [a] = flatten(tmp_path / "top.col.json")["populations"]
    assert (a["path"], a["cells"], a["parts"]) == ("m/i/a", 4, 3)


def test_another_model_drops_the_old_settings():
    chip = {"defaults": {"population": {"model": {"name": "lif", "C": 300}}},
            "populations": [pop("a", model={"name": "izhikevich"})]}
    assert flat(chip)["populations"][0]["model"]["C"] == 100


def test_pins_through_two_chips(tmp_path):
    (tmp_path / "area.col.json").write_text(json.dumps({
        "format": 1, "name": "area", "chips": [{"id": "col", "use": "pd14.col.json", "n": 100}],
        "pins": [{"id": "in", "dir": "in", "lands": [{"on": "col/sensory_in"}, {"on": "col/lateral_in"}]},
                 {"id": "out", "dir": "out", "from": "col/l5_out"}]}))
    (tmp_path / "pd14.col.json").write_bytes((EXAMPLES / "pd14.col.json").read_bytes())
    w = wire("x/out", "x/in", p_scale=2)
    del w["p"]
    chip = {"format": 1, "name": "x", "chips": [{"id": "x", "use": "area.col.json"}], "wires": [w]}
    wires = [w for w in flatten(tmp_path / "x.col.json", chip)["wires"] if w["path"].startswith("w:")]
    assert [w["path"] for w in wires] == [f"w:{i}" for i in range(6)]
    assert {w["from"] for w in wires} == {"x/col/L5.exc"}
    assert (wires[0]["to"], wires[0]["p"]) == ("x/col/L4.exc", 2 * 0.0983)
    assert (wires[4]["to"], wires[4]["p"]) == ("x/col/L23.exc", 0.1)


def test_6_5_nesting_deeper_than_the_recursion_limit(tmp_path):
    depth = sys.getrecursionlimit() + 200
    for i in range(depth):
        inner = {"chips": [{"id": "c", "use": f"{i + 1}.col.json"}]} if i + 1 < depth else {"populations": [pop("a")]}
        pins = [{"id": "in", "dir": "in", "lands": [{"on": "c/in"} if i + 1 < depth else {"on": "a", "p": 1}]}]
        (tmp_path / f"{i}.col.json").write_text(json.dumps({"format": 1, "name": str(i), "pins": pins} | inner))
    assert len(flatten(tmp_path / "0.col.json")["populations"]) == 1


def test_6_6_arrays_are_checked_but_not_flattened():
    chip = {"chips": [{"id": "s", "use": "pd14.col.json", "array": [3, 4]}], "populations": [pop("a")],
            "wires": [{"id": "w", "from": "a", "to": "s[2,3]/sensory_in", "weight": 1, "delay": 1}]}
    path = EXAMPLES / "test.col.json"
    chip = {"format": 1, "name": "x"} | chip
    assert check(path, chip) == []
    with pytest.raises(NotImplementedError, match="stage 6"):
        flatten(path, chip)
    chip["wires"][0]["to"] = "s[3,0]/sensory_in"
    assert [p.code for p in check(path, chip)] == ["E08"]


def test_9_1_splitting_changes_nothing_by_itself():
    path = EXAMPLES / "pd14.col.json"
    together, apart = read(path), read(path)
    apart["layers"][0]["mode"] = "apart"
    a, b = flatten(path, together), flatten(path, apart)
    assert (a["groups"], a["wires"]) == (b["groups"], b["wires"])
    for part in b["populations"]:
        assert part.get("own_seeds", []) == []
    exc = [p for p in b["populations"] if p["group"] == "L23.exc"]
    assert [(p["path"], p["start"], p["cells"]) for p in exc] == [
        ("L23.exc@L2", 0, 6894), ("L23.exc@L3", 6894, 13789)]


def test_splitting_copies_everything_and_then_either_part_can_change():
    """L2 and L3 start as copies of L23: same kind, model and wires. One edit changes one part."""
    chip = {"layers": [SPLIT], "wires": [wire()], "populations": [
        pop("a", 9, "stellate", model={"name": "izhikevich", "C": 80})]}
    l2, l3 = flat(chip)["populations"]
    for key in ("kind", "model", "parts", "solver", "start_voltage"):
        assert l2[key] == l3[key]
    assert (l2["kind"], l2["model"]["C"]) == ("stellate", 80)
    assert flat(chip)["wires"][0]["to"] == "a"      # the same connections, over both parts
    chip["populations"][0]["sub"] = {"L2": {"model": {"C": 60}}}
    chip["wires"][0]["sub"] = [{"to": "L2", "weight": 5}]
    changed = flat(chip)
    assert [p["model"]["C"] for p in changed["populations"]] == [60, 80]
    assert {w["path"]: w["weight"] for w in changed["wires"]} == {
        "w@L2>L2": 5, "w@L2>L3": 1, "w@L3>L2": 5, "w@L3>L3": 1}


def test_reaches_lists_the_layers_a_dendrite_passes():
    def reaches(mode, layer="L5"):
        chip = {"layers": [SPLIT | {"mode": mode}], "populations": [pop("a", layer=layer)]}
        return [[place.get("sublayer", place["layer"]) for place in p["reaches"]]
                for p in flat(chip)["populations"]]
    assert reaches("together") == [["L5", "L4", "L23", "L1"]]
    assert reaches("apart") == [["L5", "L4", "L3", "L2", "L1"]]
    assert reaches("apart", "L23") == [["L2", "L1"], ["L3", "L2", "L1"]]
    assert reaches("apart", "mine") == [["mine"]]
    assert "reaches" not in flat({"populations": [pop("a", kind="pv")]})["populations"][0]


def test_9_2_apart_and_back_gives_the_same_file(tmp_path):
    chip = read(EXAMPLES / "pd14.col.json")
    for mode in ("apart", "together"):
        chip["layers"][0]["mode"] = mode
        save(chip, tmp_path / "pd14.col.json")
    assert (tmp_path / "pd14.col.json").read_bytes() == (EXAMPLES / "pd14.col.json").read_bytes()


def test_9_3_sub_has_no_effect_while_together():
    whole = {"populations": [pop("a")], "wires": [wire()]}
    sub = {"populations": [pop("a", sub={"L3": {"parts": 5}})], "wires": [wire(sub=[{"to": "L2", "p": 0}])]}
    layers = {"layers": [SPLIT | {"mode": "together"}]}
    assert flat(whole | layers) == flat(sub | layers)


def test_9_4_dividing_a_wire():
    chip = {"layers": [SPLIT], "populations": [pop("a", 9), pop("b", 5, layer="L4")]}

    def paths(w):
        return {w["path"]: (w["from"], w["to"], w.get("p")) for w in flat(chip | {"wires": [w]})["wires"]}
    assert paths(wire()) == {"w": ("a", "a", 0.5)}
    assert paths(wire("b", sub=[{"to": "L2", "p": 0.1}])) == {
        "w@*>L2": ("b", "a@L2", 0.1), "w@*>L3": ("b", "a@L3", 0.5)}
    assert list(paths(wire(sub=[{"from": "L2", "p": 0}]))) == ["w@L3>L2", "w@L3>L3"]
    assert paths(wire(sub=[{"p": 0, "to": "L2"}, {"p": 0.2, "to": "L2", "from": "L3"}]))["w@L3>L2"][2] == 0.2
    assert paths(wire("a@L2", "b", sub=[])) == {"w": ("a@L2", "b", 0.5)}
    assert paths(wire("a", "a@L3", sub=[])).keys() == {"w@L2>*", "w@L3>*"}


def test_9_4_a_fixed_count_is_shared_by_cells():
    chip = {"layers": [SPLIT], "populations": [pop("a", 9)]}
    for rule, order in (("fixed_in", [3, 3, 7, 7]), ("fixed_out", [3, 7, 3, 7])):
        wires = flat(chip | {"wires": [wire(cells=rule, count=10, sub=[])]})["wires"]
        assert [w["count"] for w in wires] == order


def test_a_part_that_sets_a_value_uses_its_own_seed():
    chip = {"layers": [SPLIT], "populations": [pop("a", sub={"L3": {"model": {"threshold": -45}, "share": 0}})]}
    l2, l3 = flat(chip)["populations"]
    assert (l2["cells"], l2["own_seeds"], l2["model"]["threshold"]) == (10, [], -50)
    assert (l3["cells"], l3["own_seeds"], l3["model"]["threshold"]) == (0, ["threshold"], -45)


def test_9_6_naming_a_part_while_together():
    chip = {"format": 1, "name": "x", "layers": [SPLIT | {"mode": "together"}], "populations": [pop("a")],
            "devices": [{"id": "r", "kind": "recorder", "on": ["a@L2"], "what": "rate"}],
            "wires": [wire("a@L2"), wire(id="v", site={"layer": "L2"})]}
    network = Network(EXAMPLES / "test.col.json", chip)
    assert network.problems == []
    assert [w["path"] for w in network.wires] == ["v"]
    assert network.wires[0]["site"] == {"layer": "L23"}
    assert network.devices[0]["on"] == ["a"]
    assert len(network.notes) == 2 and "paused" in network.notes[1]


def test_unfinished_pins_are_noted():
    chip = {"format": 1, "name": "x", "populations": [pop("a")], "wires": [wire("a", "in")],
            "pins": [{"id": "in", "dir": "in", "lands": []}]}
    del chip["wires"][0]["p"]
    network = Network(EXAMPLES / "test.col.json", chip)
    assert (network.problems, network.wires, network.notes) == ([], [], ["in lands nowhere yet"])
