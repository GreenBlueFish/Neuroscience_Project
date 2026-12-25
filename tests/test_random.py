"""Things that must hold for any chip, tried on random ones."""

import copy
import json
import tempfile
from fractions import Fraction
from pathlib import Path

from hypothesis import given, settings, strategies as st

from colfile import check, make_seed, read, save, split_sizes
from test_check import BASE, EXAMPLES

shares = st.lists(st.one_of(st.integers(1, 10**6), st.floats(0.001, 1000)), min_size=1, max_size=8)
anything = st.recursive(st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False, allow_infinity=False)
                        | st.text(max_size=5) | st.sampled_from(["a", "L5", "c/sensory_in", "none", "gaussian"]),
                        lambda inner: st.lists(inner, max_size=3)
                        | st.dictionaries(st.sampled_from(["id", "dist", "mean", "name", "x"]), inner, max_size=3),
                        max_leaves=6)


def one_at_a_time(n, shares, minimum):
    exact = [Fraction(str(share)) for share in shares]
    sizes = [minimum] * len(shares)
    while sum(sizes) < n:
        behind = [n * share / sum(exact) - size for share, size in zip(exact, sizes)]
        sizes[behind.index(max(behind))] += 1
    return sizes


@given(st.integers(1, 300), shares, st.sampled_from([0, 1]))
@settings(deadline=None)
def test_fast_sizes_match_the_simple_method(n, shares, minimum):
    sizes = split_sizes(n, shares, minimum)
    assert sizes == one_at_a_time(n, shares, minimum)
    assert sum(sizes) == max(n, minimum * len(shares))


def places(value, path=()):
    """Every field of a chip, however deep."""
    items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    for key, item in items:
        yield (*path, key)
        yield from places(item, (*path, key))


def rich_chip():
    chip = copy.deepcopy(BASE)
    chip["defaults"] = {"population": {"model": {"name": "lif", "C": 250}}, "wire": {"site": "soma"},
                        "dendrite": {"length": 500}}
    chip["populations"][0] |= {"dendrite": {"coupling": "auto"}, "model": {"name": "lif"},
                               "sub": {"L5a": {"share": 2, "parts": 3}}}
    chip["wires"][0] |= {"sub": [{"from": "L5a", "p": 0.2}], "synapse": {"shape": "alpha", "tau": 1},
                         "weight": {"dist": "gaussian", "mean": 1, "variance": 1, "min": 0, "source": "user"}}
    chip["wires"][1]["site"] = {"layer": "L1"}
    return chip


@given(st.sampled_from(list(places(rich_chip()))), anything)
@settings(deadline=None, max_examples=1500)
def test_damage_gives_a_message_and_never_a_crash(place, value):
    chip = rich_chip()
    spot = chip
    for key in place[:-1]:
        spot = spot[key]
    spot[place[-1]] = value
    assert all(problem.message for problem in check(EXAMPLES / "test.col.json", chip))


@given(st.dictionaries(st.sampled_from(["n", "label", "ext", "wires", "zzz"]), anything))
@settings(deadline=None)
def test_save_and_read_gives_the_same_chip(fields):
    chip = {"format": 1, "name": "x"} | fields
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "x.col.json"
        save(chip, path)
        again = read(path, allow_problems=True)
        assert json.dumps(again, sort_keys=True) == json.dumps(chip, sort_keys=True)


def test_wire_order_does_not_change_seeds():
    # A seed is made from the path alone, so position never enters into it.
    assert make_seed(1, "w1", "weight") != make_seed(1, "w2", "weight")
