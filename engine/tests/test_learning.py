"""Stage 5: weights change exactly as the rule says, and nothing else does. Numbers are requirements."""

import copy

import numpy as np
import pytest

from colengine import Engine
from chips import EXAMPLES, chip, pop, run, wire
from test_engine import busy, everything

STDP = {"rule": "stdp", "a_plus": 0.01, "a_minus": 0.0105, "tau_plus": 20, "tau_minus": 20, "w_max": 200,
        "spike_cost": 0.003}
QUIET = {"model": {"name": "lif", "C": 1e6, "refractory": 0}}        # it only fires when it is told to
TIRING = {"rule": "depress_facilitate", "U": 0.5, "tau_recover": 800, "tau_facilitate": 0}
SAMPLE = {"dist": "gaussian", "mean": 100, "variance": 400, "min": 0}


def fire_at(net, times, until=0):
    """Run to the end of the last step in {group: {step: cells}}. A cell told to fire in step s fires then."""
    last = max(until, *(step for steps in times.values() for step in steps))
    for step in range(net._core.now + 1, last + 1):
        for group, steps in times.items():
            if step in steps:
                net[group].fire(steps[step])
        net.step()


class ByHand:
    """The table of the stage 5 document, worked out without the engine: every pair is added up."""

    def __init__(self, w, rule, h=0.1):
        self.w, self.r, self.h, self.arrived, self.fired = min(w, rule["w_max"]), rule, h, [], []

    def fade(self, now, times, tau):
        return sum(np.exp(-(now - t) * self.h / tau) for t in times)

    def clip(self, w):
        self.w = min(max(w, 0), self.r["w_max"])

    def arrives(self, now, learns=True):
        if learns:
            self.clip(self.w - self.r["a_minus"] * self.r["w_max"] * self.fade(now, self.fired, self.r["tau_minus"]))
        self.arrived.append(now)

    def fires(self, now, learns=True):
        if learns:
            x = self.fade(now, self.arrived, self.r["tau_plus"])
            self.clip(self.w + (self.r["a_plus"] * x - self.r.get("spike_cost", 0)) * self.r["w_max"])
        self.fired.append(now)


def by_hand(w, rule, sent, fired, delay, end, off=()):
    """One connection. A spike of step s arrives when s + delay steps are done, just before the next one."""
    hand = ByHand(w, rule)
    events = [(s, 0, "fires") for s in fired if s <= end] + [(s + delay, 1, "arrives") for s in sent if s + delay < end]
    for now, _, what in sorted(events):
        getattr(hand, what)(now, not any(a <= now - (what == "fires") < b for a, b in off))
    return hand.w


# -- 1. the rule --------------------------------------------------------------------

@pytest.mark.parametrize("seed", range(6))
def test_1_1_every_weight_as_by_hand(seed):
    rng = np.random.default_rng(seed)
    rule = STDP | {"tau_plus": float(rng.integers(5, 40)), "tau_minus": float(rng.integers(5, 40)),
                   "a_minus": float(rng.choice([0.004, 0.0105])), "spike_cost": float(rng.choice([0, 0.003]))}
    delay = {"dist": "gaussian", "mean": 2, "variance": 1, "min": 0.1}
    net = run(chip(pop("a", 6, **QUIET), pop("b", 4, **QUIET),
                   wires=[wire(cells="all", weight=SAMPLE, delay=delay, learning=rule)], run={"seed": seed}))
    w, pairs = net["w"].weight, net["w"].pairs
    delays = np.rint(net["w"].delay / net.h).astype(int)
    a, b = ({s: np.flatnonzero(rng.random(n) < 0.5) for s in rng.choice(np.arange(1, 4001), 250, False)} for n in (6, 4))
    fire_at(net, {"a": a, "b": b | {4001: [0]}})
    got = net["w"].weight
    for k, (i, j) in enumerate(pairs):
        want = by_hand(w[k], rule, [s for s in a if i in a[s]], [s for s in b if j in b[s]] + [4001] * int(j == 0),
                       delays[k], 4001)
        assert got[k] == pytest.approx(want, rel=1e-9, abs=1e-9)
    assert np.abs(got - w).max() > 20


def test_a_spike_that_arrives_in_the_step_of_firing_helped():
    """Arrivals come first in a step. One that arrives right after it came too late."""
    for sent, grows in ((10, True), (11, False)):
        net = run(chip(pop("a", **QUIET), pop("b", **QUIET), wires=[wire(cells="all", weight=100, delay=1,
                                                                        learning=STDP | {"spike_cost": 0})]))
        fire_at(net, {"a": {sent: [0]}, "b": {21: [0]}})
        net.step(30)
        assert (net["w"].weight[0] > 100) == grows


def test_1_2_weights_stay_in_their_range():
    rule = STDP | {"a_plus": 0.3, "a_minus": 0.3, "w_max": 90}
    net = run(chip(pop("a", 10, **QUIET), pop("b", 10, **QUIET), wires=[wire(cells="all", weight=SAMPLE, delay=1,
                                                                             learning=rule)]))
    assert net["w"].weight.max() == 90              # one that starts above is lowered
    rng = np.random.default_rng(1)
    for _ in range(300):
        for group in ("a", "b"):
            net[group].fire(np.flatnonzero(rng.random(10) < 0.2))
        net.step(20)
        w = net["w"].weight
        assert w.min() >= 0 and w.max() <= 90
    assert (w == 0).any() and (w == 90).any()


def learning(**more):
    """The busy network of stage 2, with one wire that learns."""
    data = busy(**more)
    data["wires"][0]["learning"] = STDP | {"a_plus": 0.05, "a_minus": 0.05}
    return data


def test_1_3_switched_off_no_weight_changes_and_the_spikes_are_the_same():
    plain, off, on = run(busy()), run(learning()), run(learning())
    off.learning = False
    before = off["ab"].weight
    for net in (plain, off, on):
        net.run(150)
    assert (off["ab"].weight == before).all() and not off.has_learned
    assert (everything(off) == everything(plain)).all()
    assert (on["ab"].weight != before).mean() > 0.9
    now = on["ab"].weight
    on.learning = False
    on.run(100)
    assert (on["ab"].weight == now).all()
    on.learning = True
    on.run(50)
    assert (on["ab"].weight != now).any()


def test_x_and_y_go_on_while_the_switch_is_off():
    net = run(chip(pop("a", **QUIET), pop("b", **QUIET), wires=[wire(cells="all", weight=100, delay=1, learning=STDP)]))
    a, b = {s: [0] for s in range(10, 900, 70)}, {s: [0] for s in range(45, 900, 90)}
    fire_at(net, {"a": {s: c for s, c in a.items() if s <= 300}, "b": {s: c for s, c in b.items() if s <= 300}}, 300)
    net.learning = False
    fire_at(net, {"a": {s: c for s, c in a.items() if 300 < s <= 600}, "b": {s: c for s, c in b.items() if 300 < s <= 600}}, 600)
    net.learning = True
    fire_at(net, {"a": {s: c for s, c in a.items() if s > 600}, "b": {s: c for s, c in b.items() if s > 600}}, 900)
    assert net["w"].weight[0] == pytest.approx(by_hand(100, STDP, a, b, 10, 900, off=[(300, 600)]), rel=1e-9)


def test_1_5_the_same_weights_at_any_pace():
    nets = [run(learning()) for _ in range(3)]
    nets[0].run(120)
    for _ in range(1200):
        nets[1].step()
    for ms in (0.1, 33, 6.9, 80):
        nets[2].run(ms)
    assert all((everything(net) == everything(nets[0])).all() for net in nets[1:])


def test_1_6_every_kind_of_wire_learns_as_by_hand():
    """Any wiring, delay and landing place, inhibitory wires too, and a layer that is split."""
    data = chip(pop("a", 12, "pyramidal", **QUIET) | {"layer": "L23"}, pop("b", 5, **QUIET),
                wires=[wire("w1", "a", "b", cells="random_multi", p=0.5, weight=SAMPLE, delay=1.5, learning=STDP),
                       wire("w2", "b", "a", p=0.6, weight=SAMPLE, delay=3, site={"distance": 0.7}, learning=STDP),
                       wire("w3", "a", "a", cells="fixed_in", count=4, weight=SAMPLE, delay=0.4, learning=STDP)],
                layers=[{"id": "L23", "mode": "apart", "sublayers": [{"id": "L2", "share": 1}, {"id": "L3", "share": 2}]}])
    net, rng = run(data), np.random.default_rng(3)
    before = {name: (net[name].weight, net[name].pairs, np.rint(net[name].delay / net.h).astype(int))
              for name in ("w1", "w2", "w3")}
    fires = {g: {s: np.flatnonzero(rng.random(n) < 0.4) for s in rng.choice(np.arange(1, 2000), 120, False)}
             for g, n in (("a", 12), ("b", 5))}
    fire_at(net, fires, 2000)
    for name, (one, two) in {"w1": "ab", "w2": "ba", "w3": "aa"}.items():
        w, pairs, delays = before[name]
        for k, (i, j) in enumerate(pairs):
            want = by_hand(w[k], STDP, [s for s in fires[one] if i in fires[one][s]],
                           [s for s in fires[two] if j in fires[two][s]], delays[k], 2000)
            assert net[name].weight[k] == pytest.approx(want, rel=1e-9, abs=1e-9)


# -- a rule of your own ---------------------------------------------------------------

class Mine:
    settings = {"a_plus": 0.05, "a_minus": 0.05, "tau_plus": 20, "tau_minus": 20, "w_max": 200, "spike_cost": 0.003}

    def arrives(self, w, x, y, s):
        return w - s.a_minus * s.w_max * y

    def fires(self, w, x, y, s):
        return w + (s.a_plus * x - s.spike_cost) * s.w_max


def test_1_7_stdp_again_in_python_gives_the_same_weights():
    data = learning()
    data["wires"][0]["learning"] = {"rule": "plugin:mine", "a_plus": 0.05}
    ours, theirs = run(learning()), run(data, rules={"mine": Mine})
    for net in (ours, theirs):
        net.run(200)
    assert np.allclose(ours["ab"].weight, theirs["ab"].weight, rtol=1e-12)
    assert (everything(ours)[:-200] == everything(theirs)[:-200]).mean() > 0.99


def test_mistakes_in_a_rule_are_named():
    def with_rule(rule, **more):
        data = learning()
        data["wires"][0]["learning"] = {"rule": "plugin:mine", **more}
        return run(data, rules={"mine": rule})
    with pytest.raises(ValueError, match='ab: the learning rule Mine has no setting "rat"'):
        with_rule(Mine, rat=1)
    with pytest.raises(ValueError, match='"mine" is not here'):
        data = learning()
        data["wires"][0]["learning"] = {"rule": "plugin:mine"}
        run(data)

    class Nothing(Mine):
        def fires(self, w, x, y, s):
            w += 1

    class NotANumber(Mine):
        def fires(self, w, x, y, s):
            return w * np.nan

    class Wrong(Mine):
        def fires(self, w, x, y, s):
            return w[:-1]
    for rule, words in ((Nothing, "must give back"), (NotANumber, "not a number"), (Wrong, "broadcast|shape")):
        with pytest.raises(Exception, match=words):
            with_rule(rule).run(100)


class Bcm:
    """Grows above a limit and shrinks below it. The limit of each cell follows how much it fires."""
    settings = {"rate": 0.002, "w_max": 200, "tau_limit": 500}
    cell_memories = {"limit": "tau_limit", "count": None}

    def fires(self, w, x, y, s, m):
        return w + s.rate * s.w_max * x * (y - m.limit)

    def cell_fired(self, y, s, m):
        m.limit += 0.1 * y
        m.count = m.count + 1


def test_1_8_a_rule_with_a_memory_for_each_cell():
    data = learning()
    data["wires"][0]["learning"] = {"rule": "plugin:bcm"}
    seen = []

    class Watched(Bcm):
        def cell_fired(self, y, s, m):
            super().cell_fired(y, s, m)
            seen.append(m.count.copy())
    net = run(data, rules={"bcm": Watched})
    net.run(200)
    spikes = np.bincount(net["b"].spikes[1])
    assert max(row.max() for row in seen) == spikes.max()       # it never fades, and goes up once for each spike
    assert (net["ab"].weight != net["ab"].first_weight.astype(float)).any()


class Rewarded:
    settings = {"rate": 0.05, "w_max": 200, "tau_note": 300}
    memories = {"note": "tau_note"}
    signals = ["reward"]

    def arrives(self, w, x, y, s, m):
        m.note -= y
        return w

    def fires(self, w, x, y, s, m):
        m.note += x
        return w

    def signal(self, name, value, w, s, m):
        return w + s.rate * s.w_max * value * m.note


def test_1_8_a_reward_in_python_and_in_cpp_as_by_hand():
    def network(rule):
        flat = run(chip(pop("a", 3, **QUIET), pop("b", 2, **QUIET), wires=[
            wire(cells="all", weight=100, delay=1)]))._plan.flat
        flat["wires"][0]["learning"] = rule
        return Engine(flat, rules={"mine": Rewarded})
    settings = {"rate": 0.05, "w_max": 200, "tau_note": 300}
    rng = np.random.default_rng(2)
    a, b = ({s: np.flatnonzero(rng.random(n) < 0.5) for s in rng.choice(np.arange(1, 3000), 40, False)}
            for n in (3, 2))
    results = []
    for rule in ({"rule": "plugin:mine"} | settings, {"rule": "reward_test"} | settings):
        for reward in (True, False):
            net = network(rule)
            for now, value in ((1000, 1), (2000, -0.5), (3000, 1)):
                fire_at(net, {g: {s: c for s, c in x.items() if now - 1000 < s <= now} for g, x in
                              (("a", a), ("b", b))}, now)
                if reward:
                    net.signal("reward", value)
            results.append(net["w"].weight)
            assert reward or (net["w"].weight == 100).all()
    assert np.allclose(results[0], results[2], rtol=1e-12) and np.abs(results[0] - 100).max() > 1

    def fade(steps, tau):
        return np.exp(-steps * 0.1 / tau)
    for k, (i, j) in enumerate(net["w"].pairs):
        came, fired = [s + 10 for s in a if i in a[s]], [s for s in b if j in b[s]]
        w = 100
        for now, value in ((1000, 1), (2000, -0.5), (3000, 1)):
            note = sum(fade(now - f, 300) * fade(f - c, 20) for f in fired for c in came if c < f <= now) - \
                sum(fade(now - c, 300) * fade(c - f, 20) for f in fired for c in came if f <= c < now)
            w = min(max(w + 0.05 * 200 * value * note, 0), 200)
        assert results[0][k] == pytest.approx(w, rel=1e-9)
    with pytest.raises(ValueError, match='listens to "treat"'):
        net.signal("treat")


# -- 2. helpers and short-term change --------------------------------------------------

class Leaky:
    settings = {"C": 250, "tau_m": 10, "E_leak": -65, "threshold": -50, "reset": -65, "refractory": 2}
    resting = "E_leak"

    def slope(self, v, current, s):
        return (s.E_leak - v) / s.tau_m + current / s.C

    def spikes(self, v, s):
        return v >= s.threshold

    def after_spike(self, v, s):
        return s.reset


@pytest.mark.parametrize("model", [{"name": "lif"}, {"name": "izhikevich"}, {"name": "plugin:leaky"}])
def test_2_1_the_adaptive_threshold(model):
    adaptive = {"step": 2, "tau": 400}
    data = busy()
    for p in data["populations"]:
        p["model"] = model
    data["populations"][1]["adaptive_threshold"] = adaptive
    net, plain = (run(x, models={"leaky": Leaky}) for x in (data, copy.deepcopy(data)))
    del plain._plan.flat_of["b"]["adaptive_threshold"]
    plain._plan.adapt(plain._plan.populations[1])
    for one in (net, plain):
        one.run(300)
    times, cells = net["b"].spikes
    want = [sum(2 * np.exp(-(3000 - round(t * 10)) * 0.1 / 400) for t in times[cells == c]) for c in range(10)]
    assert net["b"].raised == pytest.approx(np.array(want), rel=1e-9)
    assert (plain["b"].raised == 0).all() and (net["a"].raised == 0).all()
    assert 0 < len(times) < 0.7 * len(plain["b"].spikes[0])


def test_an_adaptive_threshold_fires_as_if_it_was_moved_by_hand():
    data = busy()
    data["populations"][1]["adaptive_threshold"] = {"step": 1.5, "tau": 300}
    auto, hand = run(data), run(busy())
    up, last = np.zeros(10), 0
    for step in range(1500):
        up *= np.exp(-0.1 / 300)
        hand["b"].set(threshold=-50 + up)
        hand.step()
        up[hand["b"].spiked] += 1.5
    auto.run(150)
    assert all((x == y).all() for x, y in zip(auto["b"].spikes, hand["b"].spikes)) and len(auto["b"].spikes[0]) > 20


def test_an_adaptive_threshold_needs_a_threshold():
    class None_(Leaky):
        settings = {"C": 250, "tau_m": 10, "E_leak": -65, "level": -50, "reset": -65}

        def spikes(self, v, s):
            return v >= s.level
    with pytest.raises(ValueError, match='setting called "threshold"'):
        run(chip(pop(model={"name": "plugin:x"}, adaptive_threshold={"step": 1, "tau": 10})), models={"x": None_})


def sizes(net, gaps):
    """How much current each spike of a burst brings, in shares of the weight."""
    out = []
    for gap in gaps:
        net.step(round(gap / net.h))
        before = net["b"].current[0]
        net["a"].fire([0])
        net.step(3)                     # it fires in the first and arrives at the start of the third
        out.append((net["b"].current[0] - before * np.exp(-0.3 / 0.5)) / np.exp(-0.1 / 0.5))
    return np.array(out) / -100         # these cells inhibit


@pytest.mark.parametrize("rule", [TIRING, TIRING | {"U": 0.1, "tau_recover": 50, "tau_facilitate": 600},
                                  TIRING | {"U": 0.3, "tau_recover": 300, "tau_facilitate": 200}])
def test_2_3_short_term_change_as_by_hand(rule):
    net = run(chip(pop("a", **QUIET), pop("b", **QUIET), wires=[wire(cells="all", weight=100, short_term=rule)]))
    gaps = [30, 20, 20, 20, 5, 300, 20, 20, 3000]
    U, rec, fac = rule["U"], rule["tau_recover"], rule["tau_facilitate"]
    R, u, want = 1.0, 0.0, []
    for i, gap in enumerate(gaps):
        gone = gap + (0.3 if i else 1e9)                         # three more steps pass in each turn
        R = 1 - (1 - R) * np.exp(-gone / rec)
        u = u * np.exp(-gone / fac) if fac else 0
        u += U * (1 - u)
        want.append(u * R / U)
        R -= u * R
    got = sizes(net, gaps)
    assert got == pytest.approx(np.array(want), rel=1e-6)
    assert got[0] == pytest.approx(1)
    if rule is TIRING:
        assert got[1] == pytest.approx(0.51, abs=0.005)


def test_2_4_short_term_change_with_learning_on_the_same_wire():
    """Tiring makes spikes smaller, but not what is learned from their timing."""
    fires = {"a": {s: [0] for s in range(10, 900, 70)}, "b": {s: [0] for s in range(45, 900, 90)}}
    weights = []
    for more in ({}, {"short_term": TIRING}):
        net = run(chip(pop("a", **QUIET), pop("b", **QUIET), wires=[wire(cells="all", weight=100, delay=1, learning=STDP,
                                                                        **more)]))
        fire_at(net, fires, 900)
        weights.append(net["w"].weight[0])
    assert weights[0] == weights[1] == pytest.approx(by_hand(100, STDP, fires["a"], fires["b"], 10, 900), rel=1e-9)


def test_short_term_change_goes_back_and_keeps_its_place_when_a_delay_changes():
    data = busy()
    data["wires"][0]["short_term"] = TIRING
    data["wires"][2]["short_term"] = TIRING | {"tau_facilitate": 300}
    net, other = run(data), run(data)
    for one in (net, other):
        one.run(100)
    after = everything(net)
    for ms in (3.3, 10, 47):
        net.back(ms)
        net.run(ms)
        assert (everything(net) == after).all()
    net["aa"].set(delay=5)              # the same delay as before changes nothing
    for one in (net, other):
        one.run(50)
    assert (everything(net) == everything(other)).all()
    changed = copy.deepcopy(data)
    changed["wires"][2]["delay"] = 9
    assert net.update(EXAMPLES / "test.col.json", changed) is None
    net.run(50)
    net.back(80)                        # to before the change
    other.back(30)
    assert (everything(net) == everything(other)).all()


# -- 3. going back, saving and changing -------------------------------------------------

def test_3_3_going_back_keeps_the_latest_weights():
    net = run(learning(), save_every=5, keep=100)
    net.run(300)
    v = {}
    w = net["ab"].weight
    assert net.has_learned and net.earliest == 200
    rng = np.random.default_rng(0)
    other = run(learning())
    other.run(300)
    for _ in range(10):
        ms = net.time - rng.uniform(net.earliest, net.time)
        want = net.time - ms
        net.back(ms)
        assert want - 5 <= net.time <= want + 1e-6 and (net["ab"].weight == w).all()
        assert (net["a"].spikes[0] <= net.time).all()
        assert (net["a"].spikes[0] == other["a"].spikes[0][:len(net["a"].spikes[0])]).all()
    there = net.time
    net.run(50)
    assert (net["ab"].weight != w).any() and net.time == there + 50
    with pytest.raises(ValueError, match="to 200 ms or later, or to the very start"):
        net.back(net.time - 100)
    now = net["ab"].weight
    net.back(net.time)
    assert net.time == 0 and (net["ab"].weight == now).all()


def test_going_back_is_as_before_while_nothing_has_learned():
    net, plain = run(learning(), save_every=None), run(busy(), save_every=None)
    net.learning = False
    for one in (net, plain):
        one.run(120)
        one.back(77.7)
        one.run(10)
    assert (everything(net) == everything(plain)).all()


def test_restart_gives_the_same_run_again():
    net = run(learning())
    first = net["ab"].weight
    net.run(150)
    after = everything(net)
    net["a"].set(threshold=-52)
    net["ab"].set(weight=50)
    net.run(20)
    net.restart()
    assert net.time == 0 and (net["ab"].weight == first).all() and not net.has_learned and not net.edits
    net.run(150)
    assert (everything(net) == after).all()


def test_3_7_saved_weights_come_back_exactly(tmp_path):
    file = tmp_path / "w.npz"
    net = run(learning())
    net.run(150)
    w = net["ab"].weight
    net.save_weights(file)
    net.run(50)
    assert (net["ab"].weight != w).any()
    for one in (net, run(learning())):
        one.restart(weights=file)
        assert one.time == 0 and (one["ab"].weight == w).all()
        assert one["ab"].first_weight == pytest.approx(w, rel=1e-6)
    a, b = net, one
    for x in (a, b):
        x.run(60)
    assert (everything(a) == everything(b)).all()
    before = everything(a)
    for change in ({"run": {"seed": 5}}, {"p": 0.31}, {"cells": 41}):
        data = learning(**{k: v for k, v in change.items() if k == "run"})
        data["wires"][0] |= {k: v for k, v in change.items() if k == "p"}
        data["populations"][0] |= {k: v for k, v in change.items() if k == "cells"}
        with pytest.raises(ValueError, match="connections of ab are not the same"):
            run(data).restart(weights=file)
    file.write_bytes(b"broken")
    with pytest.raises(ValueError, match="cannot be read"):
        a.restart(weights=file)
    assert (everything(a) == before).all()          # nothing happened
    with pytest.raises(ValueError, match="No wire here learns"):
        run(busy()).save_weights(file)
    assert file.read_bytes() == b"broken"


def edited(change):
    data = learning()
    change(data, *data["wires"][:3])
    return data


@pytest.mark.parametrize("change", [
    lambda d, w, *_: w["learning"].update(a_plus=0.02), lambda d, w, *_: w["learning"].update(tau_plus=30),
    lambda d, w, *_: w.update(delay=3), lambda d, w, *_: w.update(short_term=TIRING),
    lambda d, w, back, _: back.update(weight=350), lambda d, w, back, _: back.update(delay=2),
    lambda d, *_: d["populations"][0]["model"].update(threshold=-51),
    lambda d, *_: d["populations"][1].update(adaptive_threshold={"step": 1, "tau": 500}),
    lambda d, w, *_: w.update(learning="none"), lambda d, w, back, _: back.update(learning=STDP | {"w_max": 900})])
def test_changes_that_keep_what_was_learned(change):
    net = run(learning(), save_every=5)
    net.run(100)
    w, first = net["ab"].weight, net["ab"].first_weight
    assert net.update(EXAMPLES / "test.col.json", edited(change)) is None
    assert (net["ab"].weight == w).all()
    if net["ab"].learns:
        assert (net["ab"].first_weight == first).all()
    net.run(20)
    now = net["ab"].weight
    net.back(5)
    assert (net["ab"].weight == now).all()
    net.back(20)                        # to before the change, or onto it
    assert (net["ab"].weight == now).all()
    assert net.update(EXAMPLES / "test.col.json", edited(change)) is None
    assert (net["ab"].weight == now).all()
    net.run(20)


def test_a_new_weight_starts_the_wire_again():
    net, change = run(learning(), save_every=5), lambda d, w, *_: w.update(weight=60)
    net.run(100)
    assert net.update(EXAMPLES / "test.col.json", edited(change)) is None
    assert (net["ab"].weight == 60).all() and (net["ab"].first_weight == 60).all()
    net.run(20)
    now = net["ab"].weight
    assert (now != 60).any()
    for ms in (5, 15, 10):              # after it, onto it and before it: nothing learned is lost
        net.back(ms)
        assert (net["ab"].weight == now).all()
        assert net.update(EXAMPLES / "test.col.json", edited(change)) is None
        assert (net["ab"].weight == now).all()
    net.restart()                       # the chip still says 60
    assert (net["ab"].weight == 60).all() and not net.has_learned


def test_a_lower_largest_weight_counts_at_once():
    net = run(learning())
    net.run(50)
    assert net.update(EXAMPLES / "test.col.json", edited(lambda d, w, *_: w["learning"].update(w_max=80))) is None
    assert net["ab"].weight.max() == 80


def test_edits_with_learning_can_be_played_again():
    net = run(learning())
    net.run(40)
    net.learning = False
    net.run(20)
    net.learning = True
    net["a"].fire([1, 2, 3])
    net.update(EXAMPLES / "test.col.json", edited(lambda d, w, *_: w["learning"].update(a_plus=0.03)))
    net.run(30)
    again = run(learning())
    again.play(net.edits)
    again.run(net.time - again.time)
    assert (everything(net) == everything(again)).all()


def test_looking_at_many_weights_at_once():
    net = run(learning())
    net.run(100)
    w, first = net["ab"].weight, net["ab"].first_weight
    mean, low, high = net["ab"].spread
    assert mean == pytest.approx(w.mean()) and low == np.sort(w)[len(w) // 4]
    assert high == np.sort(w)[len(w) - 1 - len(w) // 4]
    now, start = net["ab"].counts(200, 20)
    edges = np.linspace(0, 200, 21)
    assert now.sum() == start.sum() == len(w)
    assert (now == np.histogram(np.minimum(w, 199.999), edges)[0]).all()
    assert (start == np.histogram(np.minimum(first, 199.999), edges)[0]).all()


# -- random use ---------------------------------------------------------------------------

@pytest.mark.parametrize("seed", range(8))
def test_a_monkey_with_a_network_that_learns(seed):
    """Random runs, looks back, changes and restarts. Weights stay in range and are never lost."""
    rng, data = np.random.default_rng(seed), learning()
    net = run(data, save_every=5, keep=60, keep_spikes=200)
    for _ in range(60):
        what = rng.integers(8)
        w = net["ab"].weight
        if what < 3:
            net.run(float(rng.uniform(0.1, 20)))
        elif what == 3 and net.time > net.earliest:
            net.back(float(rng.uniform(0, net.time - net.earliest)))
            if net.has_learned:
                assert (net["ab"].weight == w).all()
        elif what == 4:
            wire = data["wires"][rng.integers(3)]
            wire["learning"] = "none" if rng.random() < 0.3 else STDP | {"w_max": 400, "a_plus": float(rng.uniform(0, 0.1))}
            assert net.update(EXAMPLES / "test.col.json", data) is None
        elif what == 5:
            wire = data["wires"][rng.integers(3)]
            wire["delay"] = float(rng.uniform(0.1, 6))
            wire["short_term"] = "none" if rng.random() < 0.5 else TIRING | {"U": float(rng.uniform(0.1, 1))}
            assert net.update(EXAMPLES / "test.col.json", data) is None
            if net.has_learned and net._plan.wires["ab"].learned:
                assert sorted(net["ab"].weight) == sorted(w)
        elif what == 6:
            net.learning = bool(rng.random() < 0.7)
        elif rng.random() < 0.3:
            net.restart()
            assert net.update(EXAMPLES / "test.col.json", data) is None
        for name in ("ab", "ba", "aa"):
            w = net[name].weight
            assert w.min() >= 0 and (not net[name].learns or w.max() <= 400)


def test_partners_say_what_a_weight_was_at_the_start():
    net = run(learning())
    net.run(100)
    w, first, pairs = net["ab"].weight, net["ab"].first_weight, net["ab"].pairs
    a, b = pairs[len(pairs) // 2]
    [out] = [p for p in net["a"].partners(a) if p["wire"] == "ab"]
    order = np.argsort(out["cells"])
    assert (out["weight"][order] == w[pairs[:, 0] == a]).all() and (out["first"][order] == first[pairs[:, 0] == a]).all()
    [into] = [p for p in net["b"].partners(b, incoming=True) if p["wire"] == "ab"]
    assert sorted(into["first"]) == sorted(first[pairs[:, 1] == b])
    assert all("first" not in p for p in net["b"].partners(b))
