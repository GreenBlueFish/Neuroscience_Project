"""What the live view needs: changes from the file, firing cells, listening in, and letting go of the past."""

import copy
import threading
import time

import numpy as np
import pytest

from chips import EXAMPLES, chip, current, pop, run, wire
from colengine import Engine
from colfile import read
from test_engine import SPREAD, busy, everything, same
from test_python_models import Izhikevich, Leaky


def changed(base, *changes):
    """A copy with some values replaced. Each change is (list, id, key, ..., value)."""
    new = copy.deepcopy(base)
    for kind, name, *keys, value in changes:
        at = next(item for item in new[kind] if item["id"] == name)
        for key in keys[:-1]:
            at = at.setdefault(key, {})
        at[keys[-1]] = value
    return new


def spread(mean, variance, **more):
    return {"dist": "gaussian", "mean": mean, "variance": variance} | more


def update(net, new):
    return net.update(EXAMPLES / "test.col.json", new)


# -- new values from the file ------------------------------------------------------

LIVE = [
    [("populations", "a", "model", "threshold", spread(-51, 2))],
    [("populations", "a", "model", "C", 300)],
    [("populations", "b", "model", {"name": "lif", "tau_m": spread(12, 1, min=1), "refractory": 3})],
    [("populations", "a", "dendrite", {"length": spread(300, 100, min=10), "coupling": 0.02})],
    [("wires", "ab", "weight", spread(200, 900, min=0))],
    [("wires", "ab", "weight", 120), ("wires", "ab", "delay", spread(4, 1))],
    [("wires", "aa", "delay", 1)],
    [("wires", "bg-a", "weight", spread(90, 4000))],
    [("devices", "bg", "rate", 9)],
    [("devices", "bg", "rate", spread(8, 1))],
    [("populations", "a", "model", "threshold", -52), ("wires", "ba", "weight", SPREAD), ("devices", "bg", "rate", 7)],
]


@pytest.mark.parametrize("changes", LIVE)
def test_a_change_gives_every_cell_what_a_fresh_network_would(changes):
    new = changed(busy(), *changes)
    net, fresh = run(busy()), run(new)
    assert update(net, new) is None and net.edits
    for each in (net, fresh):
        each.run(40)
    assert same(net, fresh)
    assert update(net, new) is None and len(net.edits) <= 3         # nothing left to do


@pytest.mark.parametrize("changes", LIVE)
def test_changes_during_a_run_can_be_repeated_and_taken_back(changes):
    net, plain = run(busy(), save_every=5), run(busy())
    net.run(23)
    plain.run(23)
    assert update(net, changed(busy(), *changes)) is None
    net.run(20)
    again = run(busy())
    again.play(net.edits)
    again.run(20)
    assert same(net, again)
    after = everything(net)
    net.back(8)
    net.run(8)
    assert (everything(net) == after).all()
    net.back(22)
    assert not net.edits
    net.run(2)
    assert same(net, plain)
    assert update(net, changed(busy(), *changes)) is None           # the file still says so
    net.run(20)
    assert (everything(net) == after).all()


@pytest.mark.parametrize("changes, words", [
    ([("populations", "a", "cells", 41)], "the number of cells in a"),
    ([("populations", "a", "parts", 3)], "the parts of a"),
    ([("populations", "a", "model", {"name": "izhikevich"})], "the neuron model of a"),
    ([("populations", "a", "start_voltage", -60)], "the start voltage of a"),
    ([("wires", "ab", "p", 0.31)], "the chance of connecting in ab"),
    ([("wires", "ab", "synapse", {"shape": "alpha", "tau": 1})], "the synapse of ab"),
    ([("wires", "ba", "site", "soma")], "where it lands, in ba"),
    ([("wires", "bg-a", "delay", 3)], "the delay from a device in bg-a"),
    ([("devices", "bg", "inputs", 7)], "the timing or kind of bg"),
    ([("wires", "ab", "weight", 5), ("wires", "aa", "p", 0.1)], "the chance of connecting in aa")])
def test_what_needs_a_fresh_start_is_named_and_changes_nothing(changes, words):
    net, plain = run(busy()), run(busy())
    net.run(5)
    assert update(net, changed(busy(), *changes)) == words
    net.run(10)
    plain.run(15)
    assert same(net, plain) and not net.edits
    for key, value, words in (("step", 0.05, "the time step"), ("seed", 4, "the seed")):
        assert update(net, busy() | {"run": {key: value}}) == words
    more = busy()
    more["populations"].append(pop("c"))
    assert update(net, more) == "c was added"
    less = busy()
    less["wires"].pop(0)
    assert update(net, less) == "ab was removed"


def test_a_resting_voltage_brings_the_start_voltage_along():
    """The start voltage follows it when the file gives none, and that is no reason to start over."""
    base = chip(pop("a", 5, "pyramidal"), inputs=[current(300)])
    for rest in (-70, spread(-66, 1)):
        net = run(base)
        net.run(20)
        assert update(net, changed(base, ("populations", "a", "model", {"name": "lif", "E_leak": rest}))) is None
        assert net["a"].E_leak.mean() == pytest.approx(rest if rest == -70 else -66, abs=2)
        assert (net["a"]._members[0].dendrite["rest"] == net["a"].E_leak).all()
        assert update(net, base) is None
        assert (net["a"].E_leak == -65).all() and (net["a"]._members[0].dendrite["rest"] == -65).all()


def test_a_change_the_method_cannot_do():
    base = chip(pop("a", 3, solver="rk2"), wires=[], inputs=[current(300)])
    net, plain = run(base), run(base)
    net.run(5)
    assert "unstable" in update(net, changed(base, ("populations", "a", "model", {"name": "lif", "tau_m": 0.01})))
    net.run(20)
    plain.run(25)
    assert (net["a"].v == plain["a"].v).all() and not net.edits


@pytest.mark.parametrize("model, plugin", [("izhikevich", None), ("plugin:mine", Izhikevich), ("plugin:mine", Leaky)])
def test_changes_in_other_models(model, plugin):
    options = {"models": {"mine": plugin}} if plugin else {}
    base = chip(pop("a", 8, "pyramidal", model={"name": model}), inputs=[current(spread(400, 900))])
    new = changed(base, ("populations", "a", "model", "C", spread(150, 100)),
                  ("devices", "stim.a", "size", spread(500, 100)))
    net, fresh = run(base, **options), run(new, **options)
    assert update(net, new) is None
    for each in (net, fresh):
        each.run(80)
    assert (net["a"].v == fresh["a"].v).all() and len(net["a"].spikes[0]) > 5


def test_changes_in_a_split_layer():
    base = read(EXAMPLES / "split-layers.col.json")
    new = copy.deepcopy(base)
    new["chips"][1]["overrides"].append({"at": "L23.exc", "set": {"sub": {"L3": {"model": {"C": spread(260, 25)}}}}})
    new["chips"][0]["overrides"] = [{"at": "L4.exc-to-L23.exc", "set": {"weight": 150}}]
    path = EXAMPLES / "split-layers.col.json"
    net, fresh = Engine(path), Engine(path, new)
    assert net.update(path, new) is None
    assert {edit["path"] for edit in net.edits} == {"split/L23.exc@L3", "whole/L4.exc-to-L23.exc"}
    for each in (net, fresh):
        each.run(30)
    for group, (times, cells) in fresh.spikes.items():
        assert (net[group].spikes[0] == times).all() and (net[group].spikes[1] == cells).all()


# -- making cells fire -------------------------------------------------------------

@pytest.mark.parametrize("model, plugin", [("lif", None), ("izhikevich", None), ("plugin:mine", Izhikevich),
                                           ("plugin:mine", Leaky)])
def test_fire(model, plugin):
    """Even cells that are held far down fire, and exactly the chosen ones."""
    net = run(chip(pop("a", 10, "pyramidal", model={"name": model}), pop("b", 1), wires=[wire(p=1, delay=1)],
                   inputs=[current(-2000)]), **({"models": {"mine": plugin}} if plugin else {}))
    net.run(50)
    assert net["a"].v.max() < -70
    net["a"].fire([1, 7])
    net.step()
    times, cells = net["a"].spikes
    assert times.tolist() == [50.1, 50.1] and cells.tolist() == [1, 7]
    assert net["a"].spiked.nonzero()[0].tolist() == [1, 7]
    before = net["b"].v[0]
    net.run(2)
    assert net["b"].v[0] > before and len(net["a"].spikes[0]) == 2          # it reaches b, and is over
    net["a"].fire()
    net.step()
    assert len(net["a"].spikes[0]) == 12


def test_fire_leaves_resting_cells_alone():
    net = run(chip(pop("a", 3, model={"name": "lif", "refractory": 2})))
    net["a"].fire([0])
    net.step()
    net["a"].fire()
    net.step()
    assert net["a"].spikes[1].tolist() == [0, 1, 2]
    net.run(3)
    net["a"].fire([0])
    net.step()
    assert net["a"].spikes[1].tolist() == [0, 1, 2, 0]
    with pytest.raises(IndexError, match="cells 0 to 2"):
        net["a"].fire([3])


def test_a_pulse_repeats_exactly():
    net = run(busy(), save_every=5)
    net.run(20)                         # a saved step, so the state from before the pulse is used
    for _ in range(4):
        net["a"].fire(range(0, 40, 2))
        net.run(3)
    net.run(10)
    after, again = everything(net), run(busy())
    again.play(net.edits)
    again.run(13)
    assert (everything(again) == after).all()
    edits = list(net.edits)
    for ms in (0.1, 13, 13.1, 16, 21.9, 22):
        net.back(ms)
        net.play(edits[len(net.edits):])            # going back drops the pulses after that point
        net.run(42 - net.time)
        assert (everything(net) == after).all()
    net.back(22.1)
    net.run(5)
    plain = run(busy())
    plain.run(net.time)
    assert same(net, plain)


def test_fire_in_a_split_layer():
    net = Engine(EXAMPLES / "split-layers.col.json")
    size = net["split/L23.exc@L2"].cells
    net["split/L23.exc"].fire([size - 1, size])
    net.step()
    assert set(net["split/L23.exc"].spikes[1]) >= {size - 1, size}
    assert size - 1 in net["split/L23.exc@L2"].spikes[1] and 0 in net["split/L23.exc@L3"].spikes[1]


# -- reading -----------------------------------------------------------------------

def test_recent_spikes():
    net = run(busy())
    net.run(50)
    times, cells = net["a"].spikes
    for since in (0, 12.3, 49.9, 50, 80):
        some = net["a"].recent(since)
        assert (some[0] == times[times > since]).all() and (some[1] == cells[times > since]).all()
    assert net.recent(30)["b"][0].min() > 30


@pytest.mark.parametrize("name, group", [("split-layers", "split/L23.exc"), ("split-layers", "split/L23.exc@L3"),
                                         ("split-layers", "whole/L5.inh"), ("two-areas", "relay_first")])
def test_partners_of_one_cell(name, group):
    """Both directions agree with the full list of every wire."""
    net = Engine(EXAMPLES / f"{name}.col.json")
    plan, start = net._plan, net._plan.ends[group][0]
    every = [(w.path, plan.ends[w.source][0], plan.ends[w.target][0], net[w.path]) for w in plan.wires.values()
             if w.number >= 0]
    for cell in (0, net[group].cells - 1):
        for incoming in (False, True):
            want = {}
            for path, source, target, view in every:
                ends = view.pairs + [source, target]
                mine = ends[:, 1 if incoming else 0] == start + cell
                if mine.any():
                    want[path] = (ends[mine, 0 if incoming else 1], view.weight[mine], view.delay[mine])
            got = net[group].partners(cell, incoming)
            assert {entry["wire"] for entry in got} == set(want) and got
            for entry in got:
                cells, weight, delay = want[entry["wire"]]
                rows = lambda *columns: sorted(zip(*(np.round(c, 9).tolist() for c in columns)))
                assert rows(entry["cells"] + plan.ends[entry["population"]][0], entry["weight"], entry["delay"]) \
                    == rows(cells, weight, delay)
    with pytest.raises(IndexError):
        net[group].partners(net[group].cells)


def test_a_probe_added_during_a_run():
    net, whole = run(busy(), save_every=5), run(busy())
    net.run(20)
    probe = net.add_probe("late", "a", 3)
    net.run(20)
    whole.run(40)
    assert probe.times[0] == 20.1 and len(probe.times) == 200
    assert (net["late"].v == whole["probe"].v[200:]).all()
    net.back(10)
    assert net["late"].times[[0, -1]].tolist() == [20.1, 30]
    net.back(15)                        # to before it was there
    assert len(net["late"].times) == 0
    net.run(25)
    assert net["late"].times[[0, -1]].tolist() == [15.1, 40]
    assert (net["late"].v == whole["probe"].v[150:]).all()
    assert same(net, whole) and not net.edits


def test_probes_in_the_file_come_and_go_without_a_restart():
    net, plain = run(busy()), run(busy())
    net.run(10)
    new = busy()
    new["devices"] = [d for d in new["devices"] if d["id"] != "rec"]
    new["devices"].append({"id": "p2", "kind": "probe", "on": "b", "cell": 1})
    assert update(net, new) is None and "rec" not in net.paths and "p2" in net.paths
    net.run(10)
    assert net["p2"].times[0] == 10.1
    assert update(net, changed(new, ("devices", "p2", "cell", 2))) is None
    assert len(net["p2"].times) == 0
    assert update(net, busy()) is None and "p2" not in net.paths
    net.run(10)
    plain.run(30)
    assert same(net, plain)


# -- letting go of the past --------------------------------------------------------

def test_saving_off_and_dropping_spikes_change_no_spike():
    full = run(busy())
    full.run(450)
    for options in ({"save_every": None}, {"save_every": None, "keep_spikes": 100}, {"keep_spikes": 0, "keep": 50},
                    {"save_every": None, "keep_spikes": 0}):
        net = run(busy(), **options)
        net.run(450)
        assert (net["a"].parts_v == full["a"].parts_v).all()
        times, cells = full["a"].spikes
        assert net["a"].spikes[0].tolist() == times[times > net.kept_from].tolist()
        assert net["a"].spikes[1].tolist() == cells[times > net.kept_from].tolist()
        assert (net["probe"].v == full["probe"].v[-len(net["probe"].v) or len(full["probe"].v):]).all()
        assert net["probe"].times[-1] == 450
        starts, rates = net["a"].rate(10)
        whole = dict(zip(*(x.tolist() for x in full["a"].rate(10))))
        assert starts[-1] == 440 and all(whole[s] == r for s, r in zip(starts.tolist(), rates.tolist()))
        if "keep_spikes" in options:
            assert 0 < len(net["a"].spikes[0]) < len(times) and net.kept_from > 200
        if options.get("save_every", 1) is None:
            assert list(net._states) == [0]
        net.back(30)
        net.run(30)
        assert (net["a"].parts_v == full["a"].parts_v).all()
        assert (net["probe"].v[-1] == full["probe"].v[-1]).all()


def test_a_new_delay_after_dropping_and_going_back():
    """Spikes that are still on their way must be there, whatever was dropped."""
    nets = [run(busy(), save_every=10, keep=200), run(busy(), save_every=10, keep=200, keep_spikes=0)]
    for net in nets:
        net.run(430)
        net.back(190)
        net["aa"].set(delay=20)
        net.run(30)
    assert (nets[0]["a"].parts_v == nets[1]["a"].parts_v).all()


def test_changing_how_it_saves_during_a_run():
    net, plain = run(busy(), save_every=5), run(busy())
    net.run(30)
    net.saving(None, spikes=0)
    net.run(130)
    net.saving(2, keep=20)
    net.run(40)
    plain.run(200)
    assert (net["a"].parts_v == plain["a"].parts_v).all()
    net.back(10)
    net.run(10)
    assert (net["a"].parts_v == plain["a"].parts_v).all()


# -- building ----------------------------------------------------------------------

def test_building_can_be_stopped():
    class Stop(Exception):
        pass

    def progress(done, count):
        seen.append((done, count))
        if done == 3:
            raise Stop
    seen = []
    with pytest.raises(Stop):
        run(busy(), progress=progress)
    assert seen == [(i, 5) for i in range(4)]


def test_building_leaves_other_threads_free():
    big = chip(pop("a", 4000), pop("b", 4000), wires=[wire(p=0.5)])
    beats, done = [], threading.Event()

    def beat():
        while not done.is_set():
            beats.append(time.perf_counter())
            time.sleep(0.002)
    thread = threading.Thread(target=beat)
    thread.start()
    start = time.perf_counter()
    run(big)
    took = time.perf_counter() - start
    done.set()
    thread.join()
    assert took < 0.2 or max(np.diff(beats)) < 0.6 * took         # one wire, so one long call into C++


# -- calm small columns ------------------------------------------------------------

def test_7_1_a_calmed_column_has_as_many_inputs_as_at_full_size():
    from colfile import synapse_count
    column = read(EXAMPLES / "pd14.col.json")
    share = {p["id"]: p["share"] for p in column["populations"]}
    net = Engine(EXAMPLES / "pd14.col.json", column | {"n": 2000, "calm": True})
    wild = Engine(EXAMPLES / "pd14.col.json", column | {"n": 2000})
    got, small, want = dict.fromkeys(share, 0), dict.fromkeys(share, 0), dict.fromkeys(share, 0)
    for w in column["wires"]:
        if w["from"] in share:
            cells = net[w["to"]].cells
            got[w["to"]] += len(net[w["id"]].weight) / cells
            small[w["to"]] += len(wild[w["id"]].weight) / cells
            want[w["to"]] += synapse_count(w["p"], share[w["from"]], share[w["to"]]) / share[w["to"]]
    for group in share:
        assert got[group] == pytest.approx(want[group], rel=0.01)
        assert small[group] < want[group] / 30


def test_a_part_that_gets_its_own_spread_and_loses_it_again():
    """A part draws its own values from the first time it is given any."""
    base = read(EXAMPLES / "pd14.col.json") | {"n": 500}
    base["layers"][0]["mode"] = "apart"
    base["populations"][0]["model"] = {"name": "lif", "C": spread(250, 25)}
    new = copy.deepcopy(base)
    new["populations"][0]["sub"] = {"L3": {"model": {"C": spread(250, 25)}}}
    path = EXAMPLES / "pd14.col.json"
    net, plain, fresh = Engine(path, base, save_every=5), Engine(path, base), Engine(path, new)
    assert net.update(path, new) is None
    assert (net["L23.exc"].C == fresh["L23.exc"].C).all() and (net["L23.exc"].C != plain["L23.exc"].C).any()
    again = Engine(path, base)
    again.play(net.edits)
    assert (again["L23.exc"].C == fresh["L23.exc"].C).all()
    net.run(7)
    assert net.update(path, base) is None
    assert (net["L23.exc"].C == plain["L23.exc"].C).all()
    net.back(3)
    assert (net["L23.exc"].C == fresh["L23.exc"].C).all()
