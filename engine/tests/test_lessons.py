"""The four lessons learn what they must, from every tested start, and their twins do not.

The limits were written down before these tests existed. Never move one to make a test pass.
"""

import copy
import sys

import numpy as np
import pytest

from colengine import Engine
from colfile import read
from chips import EXAMPLES, chip, pop, run
from test_engine import busy, everything
from test_learning import QUIET, STDP, by_hand

sys.path.insert(0, str(EXAMPLES))
from make_examples import LESSONS, lesson  # noqa: E402

STARTS, MODELS = range(1, 6), ("lif", "izhikevich")


def start(name, model, seed, **play):
    """A lesson with another seed, and if asked, with other settings of its Patterns part."""
    data = lesson(name, model)
    data["run"]["seed"] = seed
    data["devices"][0]["play"] |= play
    return run(data, save_every=None, keep_spikes=30000)


def strength(net):
    """The weights of the lesson's wire, in shares of the largest one."""
    return net["learns"].weight / net._plan.flat_of["learns"]["learning"]["w_max"]


def told_apart(net, rounds=200):
    """The share of patterns that can be told from which cells answer, with learning switched off.

    The first half of the rounds shows how each pattern looks, and the second half is the test.
    """
    was, net.learning = net.learning, False
    begin, every = net.time, net._plan.devices["patterns"]["play"]["every"]
    net.run(rounds * every)
    starts, which = net["patterns"].rounds(begin)
    times, cells = net["out"].recent(begin)
    answers = np.zeros((len(starts), net["out"].cells))
    np.add.at(answers, (np.searchsorted(starts, times, "right") - 1, cells), 1)
    half = rounds // 2
    typical = [answers[:half][which[:half] == k].mean(0) for k in range(which.max() + 1)]
    guess = np.argmin([((answers[half:] - x) ** 2).sum(1) for x in typical], 0)
    net.learning = was
    return (guess == which[half:]).mean()


@pytest.mark.parametrize("name", LESSONS)
def test_4_3_the_example_files_are_these_lessons(name):
    assert Engine(EXAMPLES / f"{name}.col.json")._plan.flat == run(lesson(name))._plan.flat


def test_lesson_1_one_connection():
    for begin, grows in ((5, True), (95, False)):
        data = lesson("learn-1-pair")
        data["devices"][1]["start"] = begin
        net = run(data)
        net.run(2000)
        sent, fired = (np.rint(net[g].spikes[0] * 10).astype(int).tolist() for g in ("inputs", "out"))
        assert len(sent) == 20 and len(fired) >= 19
        rule = data["wires"][0]["learning"]
        assert net["learns"].weight[0] == pytest.approx(by_hand(50, rule, sent, fired, 10, 20000), rel=1e-9)
        assert (net["learns"].weight[0] > 50) == grows


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("seed", STARTS)
def test_lesson_2_inputs_that_fire_together_win(seed, model):
    net = start("learn-2-together", model, seed)
    net.run(60000)
    w = strength(net)
    assert w[:50].mean() > 0.95 and w[50:].mean() < 0.65
    twin = start("learn-2-together", model, seed, reliable=0)
    twin.run(60000)
    w = strength(twin)
    assert abs(w[:50].mean() - w[50:].mean()) < 0.2


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("seed", STARTS)
def test_lesson_3_early_inputs_win(seed, model):
    net = start("learn-3-order", model, seed)
    net.run(20000)
    w = strength(net)
    assert w[:20].mean() > 0.8 and w[80:].mean() < 0.1
    twin = start("learn-3-order", model, seed, mixed=True)
    twin.run(20000)
    w = strength(twin)
    assert abs(w[:20].mean() - w[80:].mean()) < 0.2


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("seed", STARTS)
def test_lesson_4_two_patterns(seed, model):
    net = start("learn-4-patterns", model, seed)
    before = told_apart(net)
    net.run(100000)
    after = told_apart(net)
    print(f"{model} {seed}: {before:.2f} before, {after:.2f} after")
    assert after >= 0.9 and after > before
    twin = start("learn-4-patterns", model, seed, shared=1)     # two names for one pattern
    twin.run(100000)
    assert told_apart(twin) < 0.7
    twin = start("learn-4-patterns", model, seed)               # never allowed to learn
    twin.learning = False
    twin.run(5000)
    assert told_apart(twin) < 0.8 and (twin["learns"].weight == start("learn-4-patterns", model, seed)["learns"].weight).all()


# -- the Patterns part itself -----------------------------------------------------------

def plays(kind, size=100, **play):
    """A group that does nothing but follow a Patterns part."""
    usual = {"together": dict(cells=30, reliable=0.7), "in_order": dict(takes=20, mixed=False),
             "patterns": dict(count=3, cells=20, shared=0.5, missing=0.2, wrong=0.1, spread=10)}[kind]
    device = {"id": "p", "kind": "patterns", "on": "a", "play": {"kind": kind, "every": 50} | usual | play}
    return chip(pop("a", size, **QUIET), devices=[device])


def table(net, rounds, every=50):
    """For each round, when each cell fired after it began, or nan."""
    times, cells = net["a"].spikes
    out = np.full((rounds, net["a"].cells), np.nan)
    at = np.rint(times * 10).astype(int) - 1
    out[at // (every * 10), cells] = (at % (every * 10)) / 10
    return out


def test_patterns_have_the_right_cells_and_chances():
    net = run(plays("patterns"))
    net.run(50 * 1500)
    fired, which = table(net, 1500), net["p"].rounds()[1]
    assert np.nanmax(fired) < 10 and len(which) == 1500
    assert np.bincount(which).min() > 430
    sets = [np.flatnonzero(np.isfinite(fired[which == k]).mean(0) > 0.5) for k in range(3)]
    assert [len(s) for s in sets] == [20] * 3
    assert len(set(sets[0]) & set(sets[1]) & set(sets[2])) == 10 == len(set(sets[0]) & set(sets[1]))
    for k, mine in enumerate(sets):
        share = np.isfinite(fired[which == k]).mean(0)
        assert share[mine].mean() == pytest.approx(0.8, abs=0.02)
        assert np.delete(share, mine).mean() == pytest.approx(0.1, abs=0.01)


def test_patterns_that_share_by_chance():
    net = run(plays("patterns", count=12, cells=20, shared="chance", missing=0, wrong=0))
    net.run(50 * 200)
    fired, which = np.isfinite(table(net, 200)), net["p"].rounds()[1]
    assert (fired.sum(1) == 20).all() and len({tuple(row) for row in fired}) == len(set(which)) == 12


def test_together_fires_all_cells_equally_often():
    net = run(plays("together"))
    net.run(50 * 1500)
    times, cells = net["a"].spikes
    at = np.rint(times * 10).astype(int) - 1
    common = [np.bincount(at[(at // 500 == r) & (cells < 30)] % 500).max() for r in range(1500)]
    assert np.mean(common) == pytest.approx(21, abs=0.7)        # 70% of 30
    assert np.bincount(cells) / 1500 == pytest.approx(np.ones(100), abs=0.08)


@pytest.mark.parametrize("mixed", [False, True])
def test_in_order(mixed):
    net = run(plays("in_order", mixed=mixed))
    net.run(50 * 20)
    fired = table(net, 20)
    assert np.isfinite(fired).all() and np.allclose(np.sort(fired, 1), np.arange(100) * 0.2)
    assert ((np.diff(fired, axis=1) > 0).all()) != mixed
    assert (len({tuple(row) for row in fired}) == 20) == mixed


def test_patterns_go_back_split_and_change_during_a_run():
    data = busy()
    data["devices"].append({"id": "p", "kind": "patterns", "on": "a", "start": 20,
                            "play": {"kind": "patterns", "count": 2, "cells": 10, "shared": 0.5, "missing": 0.1,
                                     "wrong": 0.1, "spread": 5, "every": 25}})
    net = run(data)
    net.run(150)
    after = everything(net)
    for ms in (3, 31, 77.7):
        net.back(ms)
        net.run(ms)
        assert (everything(net) == after).all()
    assert net["p"].rounds()[0].tolist() == [20, 45, 70, 95, 120, 145]
    assert net["p"].rounds(45, 96)[0].tolist() == [45, 70, 95]
    changed = copy.deepcopy(data)
    changed["devices"][-1]["play"]["wrong"] = 0.6
    assert net.update(EXAMPLES / "test.col.json", changed) is None
    net.run(50)
    assert (everything(net)[:50] != after[:50]).any()
    other = run(data)
    other.play(net.edits)
    other.run(50)
    assert (everything(net) == everything(other)).all()
    net.back(120)
    net.run(70)
    assert (everything(net) == after).all()

    whole = plays("patterns", 30, count=2, cells=10)
    whole["populations"][0] |= {"layer": "L23"}
    split = copy.deepcopy(whole)
    whole["layers"] = [{"id": "L23", "mode": "together", "sublayers": [{"id": "L2", "share": 1}, {"id": "L3", "share": 2}]}]
    split["layers"] = [whole["layers"][0] | {"mode": "apart"}]
    a, b = run(whole), run(split)
    for one in (a, b):
        one.run(500)
    assert all((x == y).all() for x, y in zip(a["a"].spikes, b["a"].spikes)) and len(a["a"].spikes[0]) > 50


def test_a_seed_of_its_own():
    """With its own seed, the patterns stay when the network's seed changes."""
    def rounds(net_seed, **more):
        data = plays("patterns") | {"run": {"seed": net_seed}}
        data["devices"][0] |= more
        net = run(data)
        net.run(1000)
        return np.column_stack(net["a"].spikes).tolist()
    assert rounds(1) != rounds(2)
    assert rounds(1, seed=7) == rounds(2, seed=7) != rounds(1, seed=8)


def test_learning_in_a_large_network_stays_in_range():
    """Every wire between excitatory cells of a small column learns at once."""
    data = read(EXAMPLES / "pd14.col.json") | {"n": 500, "calm": True}
    for w in data["wires"]:
        if ".exc-to-" in w["id"] and w["id"].endswith(".exc") and not w["id"].startswith("background"):
            w["learning"] = STDP | {"w_max": 400}
    net = Engine(EXAMPLES / "pd14.col.json", data)
    net.run(300)
    moved = [np.abs(net[w].weight - net[w].first_weight).max() for w in net._plan.wires if net._plan.wires[w].learns]
    assert len(moved) > 8 and min(moved) > 0.01
