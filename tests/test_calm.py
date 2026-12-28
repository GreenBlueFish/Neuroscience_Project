"""Calm small columns: which connections are multiplied, and who decides."""

import copy
from pathlib import Path

import pytest

from colfile import flatten, read

EXAMPLES = Path(__file__).parent.parent / "examples"
PD14 = read(EXAMPLES / "pd14.col.json")


def pop(name, layer="L5", **size):
    return {"id": name, "kind": "pv", "layer": layer} | size


def wire(name, start, stop, **more):
    return {"id": name, "from": start, "to": stop, "weight": 1, "delay": 1} | \
        ({} if "_in" in stop else {"p": 0.1}) | more


def flat(chip, name="pd14"):
    return flatten(EXAMPLES / f"{name}.col.json", chip)


def by_path(network):
    return {w["path"]: w for w in network["wires"]}


@pytest.mark.parametrize("change", [{}, {"calm": False}, {"n": 77169, "calm": True}, {"n": 90000, "calm": True}])
def test_nothing_changes_when_off_or_at_full_size(change):
    plain = {k: v for k, v in PD14.items() if k != "full_n"} | {"n": change.get("n", 2000)}
    assert flat(PD14 | {"n": 2000} | change) == flat(plain)
    assert flat(plain | {"calm": True}) == flat(plain)              # no full size, so nothing to copy


def test_only_connections_from_its_own_cells():
    calm, wild = (flat(PD14 | {"n": 2000, "calm": on}) for on in (True, False))
    for path, w in by_path(calm).items():
        times = w.pop("times", None)
        assert times == (None if w["from"].startswith("background") else 77169 / 2000)
        assert w == by_path(wild)[path]
    assert {g.pop("times") for g in calm["groups"]} == {77169 / 2000}
    assert calm == wild


def areas(**more):
    return {"format": 1, "name": "areas", "populations": [pop("thalamus", "thalamus", cells=50)],
            "chips": [{"id": "a", "use": "pd14.col.json", "n": 1000}, {"id": "b", "use": "pd14.col.json", "n": 2000}],
            "wires": [wire("up", "thalamus", "a/sensory_in"), wire("down", "a/l6_out", "thalamus"),
                      wire("over", "a/l23_out", "b/sensory_in", cells="random_multi")]} | more


def calmed(chip):
    return {g["path"].split("/")[0]: g["times"] for g in flat(chip, "areas")["groups"] if "times" in g}


def test_who_decides():
    """A box first, then the column's own file, then what is around it."""
    a, b = 77169 / 1000, 77169 / 2000
    assert calmed(areas()) == {}
    assert calmed(areas(calm=True)) == {"a": a, "b": b}
    chip = areas(calm=True)
    chip["chips"][0]["calm"] = False
    assert calmed(chip) == {"b": b}
    chip["calm"] = False
    chip["chips"][0] |= {"calm": True, "full_n": 5000}
    assert calmed(chip) == {"a": 5}


def test_an_override_from_outside(tmp_path):
    from colfile import save
    save(PD14, tmp_path / "pd14.col.json")
    save(areas(), tmp_path / "areas.col.json")
    outer = {"format": 1, "name": "outer", "chips": [{"id": "x", "use": "areas.col.json", "overrides": [
        {"at": "a", "set": {"calm": True, "full_n": 3000}}]}]}
    groups = flatten(tmp_path / "outer.col.json", outer)["groups"]
    assert {g["path"].split("/")[1]: g["times"] for g in groups if "times" in g} == {"a": 3}
    save(PD14 | {"calm": True}, tmp_path / "pd14.col.json")        # the column's file says so
    groups = flatten(tmp_path / "areas.col.json", areas(calm=False))["groups"]
    assert sum("times" in g for g in groups) == 16


def test_wires_between_columns_and_the_thalamus():
    before, after = by_path(flat(areas(), "areas")), by_path(flat(areas(calm=True), "areas"))
    times = 77169 / 1000
    assert [after[p] for p in before if p.startswith("up")] == [before[p] for p in before if p.startswith("up")]
    assert after["down"]["p"] == 1                                  # `random` stops at every pair
    over = [p for p in before if p.startswith("over")]
    assert len(over) == 4 and all(after[p] == before[p] | {"times": times} for p in over)


def test_the_rule_random_and_the_ones_that_stay():
    wires = [wire(f"w{i}", "a", "b", **more) for i, more in enumerate((
        {"p": 0.02}, {"p": 0.3}, {"cells": "all"}, {"cells": "fixed_in", "count": 3},
        {"cells": "fixed_out", "count": 3}, {"cells": "one_to_one"}))]
    chip = {"format": 1, "name": "x", "calm": True, "full_n": 1000, "wires": wires,
            "populations": [pop("a", cells=50), pop("b", cells=50), pop("t", "thalamus", cells=70)]}
    new, old = by_path(flat(chip)), by_path(flat(chip | {"calm": False}))
    assert new["w0"]["p"] == pytest.approx(0.2) and new["w1"]["p"] == 1
    assert all(new[w] == old[w] for w in ("w2", "w3", "w4", "w5"))
    assert [g.get("times") for g in flat(chip)["groups"]] == [10, 10, None]     # the thalamus does not count


def test_groups_with_a_fixed_number_of_cells_do_not_shrink():
    chip = {"format": 1, "name": "x", "n": 100, "calm": True, "full_n": 1000,
            "populations": [pop("a", share=1), pop("fixed", cells=40)],
            "wires": [wire("w", "a", "fixed", p=0.05), wire("v", "fixed", "a", p=0.05)]}
    assert [g.get("times") for g in flat(chip)["groups"]] == [10, None]
    assert by_path(flat(chip))["w"]["p"] == 0.5 and by_path(flat(chip))["v"]["p"] == 0.05


def test_a_split_layer():
    chip = copy.deepcopy(PD14) | {"n": 2000, "calm": True}
    chip["layers"][0]["mode"] = "apart"
    network = flat(chip)
    assert all(w.get("times") for w in network["wires"] if not w["from"].startswith("background"))


@pytest.mark.parametrize("key, value", [("full_n", 0.5), ("full_n", "many"), ("calm", 1), ("calm", "yes")])
def test_wrong_values_are_named(key, value):
    from colfile import ChipError
    with pytest.raises(ChipError, match=key):
        flat(PD14 | {key: value})
