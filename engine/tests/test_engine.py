"""Stepping, going back, changing values, and saying no clearly. Numbers are requirements."""

import copy
import hashlib
import json
import math

import numpy as np
import pytest

from colengine import Engine, _engine
from colfile import ChipError, make_seed
from chips import EXAMPLES, chip, current, pop, run, wire

SPREAD = {"dist": "gaussian", "mean": 100, "variance": 400, "min": 0}


def busy(**more):
    """Two populations that keep firing, with spreads, delays, a dendrite and a probe."""
    background = [{"id": "bg", "kind": "background", "rate": 8, "inputs": 2500}]
    recorders = [{"id": "rec", "kind": "recorder", "on": ["a", "b"], "what": "rate"},
                 {"id": "probe", "kind": "probe", "on": "a", "cell": 3}]
    return chip(pop("a", 40, "pyramidal", model={"name": "lif", "threshold": {
                    "dist": "gaussian", "mean": -50, "variance": 1}}), pop("b", 10),
                wires=[wire("ab", "a", "b", p=0.3, weight=SPREAD, delay={"dist": "gaussian", "mean": 2, "variance": 1}),
                       wire("ba", "b", "a", p=0.4, weight=300, delay=0.8, site={"distance": 0.5}),
                       wire("aa", "a", "a", cells="random_multi", p=0.2, weight=50, delay=5),
                       wire("bg-a", "bg", "a", weight=87.8), wire("bg-b", "bg", "b", weight=87.8)],
                devices=background + recorders, **more)


def everything(net):
    """All the numbers that describe a network at one moment."""
    out = [np.array([net.time])]
    for path in ("a", "b"):
        out += [net[path].parts_v.ravel(), net[path].current, *net[path].spikes]
    return np.concatenate([*out, net["probe"].v.ravel(), net["ab"].weight, net["ab"].delay])


def same(a, b):
    a, b = everything(a), everything(b)
    return a.shape == b.shape and (a == b).all()


# -- 1. starting -------------------------------------------------------------------

def test_1_1_a_broken_chip():
    with pytest.raises(ChipError, match="E08"):
        run(chip(pop("a"), wires=[wire(stop="ghost", p=1)]))


@pytest.mark.parametrize("change, words", [
    ({"learning": {"rule": "stdp", "a_plus": 1, "a_minus": 1, "tau_plus": 1, "tau_minus": 1, "w_max": 1}}, "stage 7"),
    ({"short_term": {"rule": "depress_facilitate", "U": 1, "tau_recover": 1, "tau_facilitate": 1}}, "stage 7"),
    ({"chips": {"rule": "all"}}, "stage 6")])
def test_1_2_later_stages_are_named(change, words):
    with pytest.raises(NotImplementedError, match=f"w: .*{words}"):
        run(chip(pop("a"), pop("b"), wires=[wire(p=1, **change)]))


def test_1_2_a_solver_that_is_not_built():
    with pytest.raises(NotImplementedError, match="dormand_prince"):
        run(chip(pop("a", solver="dormand_prince")))


def test_1_3_says_how_much_memory_it_needed():
    with pytest.raises(MemoryError, match="needs about 52000"):
        run(chip(pop("a", 10**6), pop("b", 10**6), wires=[wire(cells="all")]))


# -- 2. repeatable -----------------------------------------------------------------

def test_2_1_the_same_network_on_every_computer():
    """This was worked out on Linux, and Windows must match it to the last bit."""
    rules = [wire("w1", p=0.3), wire("w2", cells="random_multi", p=0.3), wire("w3", cells="fixed_in", count=7),
             wire("w4", "b", "a", cells="fixed_out", count=5), wire("w5", "a", "a", p=0.02)]
    spread = {"weight": SPREAD, "delay": {"dist": "gaussian", "mean": 1.5, "variance": 1}}
    threshold = {"dist": "gaussian", "mean": -50, "variance": 4}
    net = run(chip(pop("a", 200, model={"name": "lif", "threshold": threshold}), pop("b", 90),
                   wires=[w | spread for w in rules]))
    digest = hashlib.sha256(net["a"].threshold.astype("<f8").tobytes())
    for w in rules:
        view = net[w["id"]]
        digest.update(view.pairs.astype("<i8").tobytes())
        digest.update(view.weight.astype("<f8").tobytes())
        digest.update(np.rint(view.delay / 0.1).astype("<i8").tobytes())
    assert digest.hexdigest() == (
        "e221ecf86c705ec4f8e15c349a196de18f8d2b45e2a57ad44f8c6522dd82d371")


def test_2_2_same_file_same_spikes():
    a, b, other = run(busy()), run(busy()), run(busy(run={"seed": 1}))
    for net in (a, b, other):
        net.run(50)
    assert same(a, b)
    assert len(a["a"].spikes[0]) > 20
    assert a["ab"].pairs.tolist() != other["ab"].pairs.tolist()


def test_2_3_a_new_wire_changes_no_other():
    more = busy()
    more["wires"].insert(0, wire("new", "b", "b", p=0.5))
    a, b = run(busy()), run(more)
    for path in ("ab", "ba", "aa"):
        assert (a[path].pairs == b[path].pairs).all()
        assert (a[path].weight == b[path].weight).all()


def test_2_4_steps_and_one_run_agree():
    a, b = run(busy()), run(busy(), save_every=7.3)
    for _ in range(300):
        a.step()
    b.run(30)
    assert same(a, b)


# -- 3. stepping -------------------------------------------------------------------

def test_3_2_back_and_forward():
    net, straight = run(busy(), save_every=5, keep=20), run(busy())
    net.run(60)
    straight.run(60)
    for ms in (0.1, 3, 12, 60):         # the last goes back to the very start
        net.back(ms)
        assert net.time == pytest.approx(60 - ms)
        fresh = run(busy())
        fresh.run(60 - ms)
        assert same(net, fresh)
        net.run(ms)
        assert same(net, straight)
    with pytest.raises(ValueError, match="only run for 60"):
        net.back(61)


def edit_everything(net):
    net.run(7)
    net["a"].set(threshold=-52, cells=[0, 3])
    net["ab"].set(weight=500, cells=[0, 1])
    net.run(6)
    net["ab"].set(delay=0.5)
    net["aa"].set(delay=np.linspace(1, 9, len(net["aa"].weight)))
    net["b"].set(v=np.linspace(-65, -51, 10), tau_m=12)
    net.run(5.5)
    net["bg"].set(rate=20)
    net["bg-b"].set(weight=10)
    net["a"].set(length=300, coupling=20)
    net.run(6.5)


def test_3_2_back_undoes_edits_and_keeps_earlier_ones():
    net, edited = run(busy(), save_every=4), run(busy())
    edit_everything(net)
    edit_everything(edited)
    all_edits = copy.deepcopy(net.edits)
    assert len(all_edits) == 8
    assert same(net, edited)
    net.back(15)                        # to 10 ms, after the first two edits
    assert net.edits == all_edits[:2]
    assert net["ab"].weight[:2].tolist() == [500, 500]
    fresh = run(busy())
    fresh.play(all_edits[:2])
    fresh.run(3)
    assert same(net, fresh)
    net.back(10)                        # before any edit
    assert net.edits == []
    net.run(25)
    fresh = run(busy())
    fresh.run(25)
    assert same(net, fresh)


def test_3_4_edits_play_again_on_a_fresh_network():
    net = run(busy())
    edit_everything(net)
    fresh = run(busy())
    fresh.play(json.loads(json.dumps(net.edits)))
    fresh.run(6.5)
    assert same(net, fresh)


def test_3_3_changes_are_checked():
    net = run(busy())
    before = everything(net)
    for path, change, words in [
            ("a", {"C": -5}, "above 0"), ("a", {"treshold": 1}, 'mean "threshold"'), ("a", {"coupling": -1}, "at least 0"),
            ("ab", {"weight": -1}, "at least 0"), ("ab", {"p": 1}, "Only weight and delay"),
            ("bg", {"rate": -1}, "at least 0"), ("bg", {"inputs": 5}, "one number"), ("a", {"v": math.nan}, "out of bounds")]:
        with pytest.raises((ValueError, AttributeError), match=words):
            net[path].set(**change)
    with pytest.raises(IndexError):
        net["a"].set(v=0, cells=[40])
    with pytest.raises(KeyError, match='mean "probe"'):
        net["prob"]
    assert net.edits == [] and (everything(net) == before).all()


# -- 4. correct --------------------------------------------------------------------

def first_spike(solver, step, parts=1, model="izhikevich"):
    net = run(chip(pop(kind="pyramidal" if parts > 1 else "pv", parts=parts, solver=solver, model={"name": model}),
                   inputs=[current(400, delay=step)], run={"step": step}))
    net.run(60)
    return net["a"].spikes[0][0] - step


@pytest.mark.parametrize("solver", ["rk2", "implicit", "rk4", "exponential_euler"])
@pytest.mark.parametrize("model", ["lif", "izhikevich"])
def test_4_2_a_smaller_step_is_closer(solver, model):
    if model == "izhikevich" and solver == "exponential_euler":
        pytest.skip("lif only")
    truth = first_spike("rk4", 0.001, model=model)
    coarse, fine = (abs(first_spike(solver, step, model=model) - truth) for step in (0.4, 0.01))
    assert fine < 0.03 and fine <= coarse


@pytest.mark.parametrize("solver, model", [("exact", "lif"), ("implicit", "lif"), ("implicit", "izhikevich")])
def test_4_3_stable_with_many_parts(solver, model):
    parts = 17 if solver == "exact" else 200
    net = run(chip(pop(kind="pyramidal", parts=parts, solver=solver, model={"name": model}, start_voltage=-70)))
    net.run(300)
    assert net["a"].parts_v[0] == pytest.approx([-65 if model == "lif" else -60] * parts, abs=0.01)


def test_exponential_euler_is_stable_too():
    """It never blows up, but with many short parts it is slow to settle, so it is not exact."""
    net = run(chip(pop(kind="pyramidal", parts=200, solver="exponential_euler", start_voltage=-70)))
    net.run(300)
    assert ((net["a"].parts_v > -70) & (net["a"].parts_v < -65)).all()


def test_4_4_solvers_agree_on_a_small_response():
    def response(solver):
        net = run(chip(pop("a", kind="stellate"), pop("b", kind="pyramidal", parts=3, solver=solver),
                       wires=[wire(cells="all", weight=87.8, site={"distance": 1})]))
        net["a"].set(v=0)
        net.run(12)
        return net["b"].parts_v[0]
    exact = response("exact")
    for solver, close in (("rk2", 2e-3), ("rk4", 1e-4), ("implicit", 5e-3), ("exponential_euler", 5e-3)):
        assert response(solver) == pytest.approx(exact, abs=close)


@pytest.mark.parametrize("solver", ["rk2", "rk4"])
def test_4_6_unstable_solvers_are_refused(solver):
    long = pop(kind="pyramidal", parts=30, solver=solver)
    with pytest.raises(ValueError, match=r"a: .*unstable with a step of 0.1 ms. The largest safe step is") as error:
        run(chip(long))
    limit = float(str(error.value).split()[-2])
    net = run(chip(long | {"start_voltage": -70}, run={"step": limit}))
    net.step(3000)
    assert abs(net["a"].parts_v + 65).max() < 5
    with pytest.raises(ValueError, match="only works for lif"):
        run(chip(pop(solver="exact", model={"name": "izhikevich"})))


def test_4_6_an_edit_that_would_be_unstable_changes_nothing():
    net = run(chip(pop(kind="pyramidal", solver="rk2")))
    with pytest.raises(ValueError, match="largest safe step"):
        net["a"].set(length=5)
    assert net["a"].length[0] == 500 and net.edits == []
    net.run(5)


def test_the_solver_auto_picks():
    def picked(parts, model="lif", **more):
        return run(chip(pop(kind="pyramidal", parts=parts, model={"name": model}, **more)))["a"].solver
    assert [picked(p) for p in (2, 8, 9)] == ["exact", "exact", "implicit"]
    assert [picked(p, "izhikevich") for p in (2, 3)] == ["rk2", "implicit"]
    assert picked(2, "izhikevich", dendrite={"length": 5}) == "implicit"    # rk2 would blow up


def test_nothing_moves_at_rest():
    net = run(chip(pop("a", 5, "pyramidal"), pop("b", 5, model={"name": "izhikevich"}),
                   wires=[wire(p=0.5)]))
    net.run(100)
    assert net["a"].parts_v == pytest.approx(-65, abs=1e-9)
    assert (net["b"].v == -60).all()


def test_responses_add_up():
    def response(*sizes):
        net = run(chip(pop("a", kind="pyramidal", model={"name": "lif", "threshold": 999}),
                       inputs=[(d | {"id": f"s{i}"}, w | {"id": f"w{i}", "from": f"s{i}"}) for i, (d, w) in enumerate(
                           [current(size, site=site, start=start) for size, site, start in sizes])]))
        net.run(20)
        return net["a"].parts_v[0] + 65
    one, two = (100, "soma", 0), (50, {"distance": 0.5}, 5)
    assert response(one, two) == pytest.approx(response(one) + response(two), abs=1e-10)


def test_refractory_time_and_reset():
    net = run(chip(pop(model={"name": "lif", "refractory": 3, "reset": -70}), inputs=[current(1000)]))
    while not net["a"].spiked[0]:
        net.step()
    held = 0
    while net["a"].v[0] == -70:
        net.step()
        held += 1
    assert held == 31                   # 30 steps held, and the next one moves


# -- wires and devices ---------------------------------------------------------------

@pytest.mark.parametrize("rule, more", [("random", {"p": 0.3}), ("random", {"p": 1}), ("random", {"p": 0}),
                                        ("random_multi", {"p": 0.3}), ("fixed_in", {"count": 7}),
                                        ("fixed_out", {"count": 19}), ("one_to_one", {}), ("all", {})])
@pytest.mark.parametrize("own", [True, False])
@pytest.mark.parametrize("stop", ["a", "b"])
def test_wiring_rules(rule, more, own, stop):
    if rule == "one_to_one" and stop == "a" and not own:
        pytest.skip("stage 1 refuses this")
    net = run(chip(pop("a", 20), pop("b", 20), wires=[wire(stop=stop, cells=rule, self=own, **more)]))
    pairs = net["w"].pairs
    possible = 400 - (20 if stop == "a" and not own else 0)
    assert pairs.size == 0 or (pairs.min() >= 0 and pairs.max() < 20)
    if stop == "a" and not own:
        assert (pairs[:, 0] != pairs[:, 1]).all()
    if rule != "random_multi":
        assert len(np.unique(pairs, axis=0)) == len(pairs)
    expected = {"all": possible, "one_to_one": 20, "fixed_in": 140, "fixed_out": 380}.get(rule)
    if rule == "random":
        expected = {0: 0, 1: possible}.get(more["p"])
        if expected is None:
            assert abs(len(pairs) - 0.3 * possible) < 4 * math.sqrt(0.21 * possible)
    if expected is not None:
        assert len(pairs) == expected
    if rule == "fixed_in":
        assert (np.bincount(pairs[:, 1], minlength=20) == 7).all()
    if rule == "fixed_out":
        assert (np.bincount(pairs[:, 0], minlength=20) == 19).all()
    if rule == "one_to_one":
        assert (pairs[:, 0] == pairs[:, 1]).all()


def test_every_pair_is_as_likely():
    counts = np.zeros((6, 6))
    for seed in range(2000):
        net = run(chip(pop("a", 6), wires=[wire(stop="a", p=0.25)], run={"seed": seed}))
        np.add.at(counts, tuple(net["w"].pairs.T), 1)
    assert (np.diag(counts) == 0).all()
    others = counts[~np.eye(6, dtype=bool)]
    assert abs(others - 500).max() < 5 * math.sqrt(2000 * 0.1875)


def test_too_many_partners():
    with pytest.raises(ValueError, match="w: count is 6, but a cell has only 5"):
        run(chip(pop("a", 5), pop("b", 5), wires=[wire(cells="fixed_in", count=6)]))


def test_wide_targets_give_the_same_network():
    """Populations above 4 billion cells use wider numbers. Nobody can test that size, so force it."""
    def build(wide):
        core = _engine.Engine(0.1)
        s, v = _engine.Spread(1, 0, 0, 9, False), [np.full(5, x) for x in (250.0, 10, -65, -50, -65, 2)]
        core.add_population(5, "lif", 1, 5, v, [], 0)
        channel = core.channel(0, 0, False, 0.5)
        core.add_wire("random", 7, 0.5, 0, (0, 5, 0, 5), False, 1, 8, s, 9, s, [(0, 0, 5, 0)],
                      [(5, 0, 0, channel)], wide, -1)
        core.start(0, "exact", np.full((1, 5), -40.0))
        core.run(50)
        return core.values(0), core.wire(0)
    (v1, w1), (v2, w2) = build(False), build(True)
    assert (v1 == v2).all() and all((a == b).all() for a, b in zip(w1, w2))


def test_background_rate_and_spread():
    """Counts per step follow Poisson: the mean and the variance agree."""
    for inputs, count in ((1000, 0.8), (2_000_000, 1600)):          # the second is split into four draws
        net = run(chip(pop("a", 50), devices=[{"id": "bg", "kind": "background", "rate": 8, "inputs": inputs}],
                       wires=[wire(start="bg", stop="a")]))
        kicks = net._core.input_trace(0, 401)[0][1:, 0]
        assert kicks.mean() == pytest.approx(count, rel=0.03)
        assert kicks.var() == pytest.approx(count, rel=0.05)


def test_background_weights_average_out():
    """2,500 inputs with weights that vary by 20 pA give each cell an average that varies by 0.4."""
    net = run(chip(pop("a", 2000), devices=[{"id": "bg", "kind": "background", "rate": 8, "inputs": 2500}],
                   wires=[wire(start="bg", stop="a", weight=SPREAD)]))
    assert net["w"].weight.mean() == pytest.approx(100, abs=0.05)
    assert net["w"].weight.std() == pytest.approx(0.4, rel=0.1)


def test_stimulators_start_stop_and_wait_for_their_delay():
    device, w = current(10, start=1, length=0.5, delay=0.3)
    net = run(chip(pop("a", 1), inputs=[(device, w | {"weight": 2})]))
    steady = net._core.input_trace(0, 30)[1][:, 0, 0]
    assert np.flatnonzero(steady).tolist() == [13, 14, 15, 16, 17]  # 1 ms and 3 steps of delay
    assert set(steady) == {0, 20}
    net = run(chip(pop("a", 1), inputs=[current(-40, start=1, pattern="pulse")]))
    assert np.flatnonzero(net._core.input_trace(0, 30)[0][:, 0, 0]).tolist() == [11]
    net.run(2)
    assert net["a"].v[0] < -65


def test_recorder_probe_and_rate():
    net = run(busy())
    net.run(35)
    assert net["probe"].v.shape == (350, 2)
    assert (net["probe"].v[-1] == net["a"].parts_v[3]).all()
    assert net["probe"].times[-1] == 35
    starts, rates = net["rec"].rate()["a"]
    assert starts.tolist() == [0, 10, 20, 30]
    spikes = (rates * np.array([10, 10, 10, 5]) / 1000 * 40).sum()
    assert spikes == pytest.approx(len(net["a"].spikes[0]))


# -- split layers and nested chips -----------------------------------------------------

LAYER = {"id": "L23", "mode": "apart", "sublayers": [{"id": "L2", "share": 1}, {"id": "L3", "share": 2}]}


def split(mode, site="soma", **more):
    cells = dict(layer="L23", model={"name": "lif", "threshold": {"dist": "gaussian", "mean": -52, "variance": 1}})
    return chip(pop("a", 9, "pyramidal", **cells | more), pop("b", 5, "stellate"), layers=[LAYER | {"mode": mode}],
                wires=[wire("ba", "b", "a", p=0.6, weight=SPREAD, site=site), wire("aa", "a", "a", p=0.5, weight=99)],
                inputs=[current(600), current(450, "b")])


@pytest.mark.parametrize("site", ["soma", {"layer": "L1"}, {"distance": 0.2}])
def test_splitting_a_layer_changes_no_spike(site):
    a, b = run(split("together", site)), run(split("apart", site))
    for net in (a, b):
        net.run(80)
    assert (a["ba"].pairs == b["ba"].pairs).all()
    assert len(a["a"].spikes[0]) > 20
    for x, y in zip(a["a"].spikes, b["a"].spikes):
        assert (x == y).all()
    assert (a["a"].parts_v == b["a"].parts_v).all()
    assert (np.concatenate([b["a@L2"].v, b["a@L3"].v]) == b["a"].v).all()


def test_one_part_changed():
    net = run(split("apart", sub={"L3": {"model": {"C": 100}, "parts": 4}}))
    assert net["a@L2"].C.tolist() == [250] * 3 and net["a@L3"].C.tolist() == [100] * 6
    assert (net["a"].threshold == run(split("together"))["a"].threshold).all()
    with pytest.raises(ValueError, match="different numbers"):
        net["a"].parts_v
    net["a"].set(threshold=-51)
    net.run(20)
    assert net["a@L3"].parts_v.shape == (6, 4)


def test_where_layers_land():
    from colengine.plan import part_for
    net = run(chip(pop("a", 9, "pyramidal", layer="L23", parts=13), pop("b", 1, "pyramidal", layer="L5", parts=13),
                   layers=[LAYER]))
    parts = {p.path: p for p in net._plan.populations}
    def at(path, layer):
        return part_for({"layer": layer}, parts[path])
    assert [at("b", layer) for layer in ("L5", "L4", "L3", "L2", "L1")] == [2, 4, 7, 9, 11]    # stretches of 2.4
    assert at("b", "L23") == 8                                      # the middle of L3 and L2 together
    assert [at("a@L3", layer) for layer in ("L3", "L2", "L1")] == [3, 7, 11]
    assert at("a@L2", "L3") == at("a@L2", "L2") == 4                # L2 cells do not reach down to L3
    assert part_for({"distance": 0}, parts["b"]) == 1 and part_for({"distance": 1}, parts["b"]) == 12


def test_two_areas_runs():
    net = Engine(EXAMPLES / "two-areas.col.json")
    net.run(150)
    times, _ = net["relay_first"].spikes
    assert len(times) and times.min() > 100     # the thalamus waits for the senses at 100 ms
    assert len(net["area1/L4.exc"].spikes[0])
