"""The runner and the glow, with no window. Numbers are requirements of docs/stage-4.md."""

import copy
import time

import numpy as np
import pytest

pytest.importorskip("colengine", reason="the engine is not installed here")
from colengine import Engine
from colfile import flatten, read
from workbench import runner as R
from workbench.activity import WATCH, Glow, History, Places, bright, rise, watch
from workbench.runner import Runner

from .conftest import ROOT

EXAMPLES = ROOT / "examples"
PUSH = {"devices": [{"id": "push", "kind": "stimulator", "pattern": "current", "start": 5, "length": 100, "size": 450}],
        "wires": [{"id": "in", "from": "push", "to": "L5.exc", "weight": 1, "delay": 0.1}]}


def flat(name="pair", **change):
    path = EXAMPLES / f"{name}.col.json"
    chip = read(path)
    if name == "pair":
        chip = chip | {"devices": PUSH["devices"], "wires": chip["wires"] + PUSH["wires"]}
    return flatten(path, chip | change)


def network(n=500):
    return flat("pd14", n=n)


@pytest.fixture
def runner():
    made = Runner()
    made.slower = 0
    yield made
    made.close()
    made._thread.join(10)
    assert not made._thread.is_alive()


def reach(runner, ms, seconds=60):
    end = time.time() + seconds
    while runner.time < ms:
        assert time.time() < end and not runner.error, runner.error
        time.sleep(0.002)


def gather(runner, into=None):
    """Everything the window would have been given, put together."""
    into = {} if into is None else into
    for group, pair in runner.take()[2].items():
        old = into.get(group)
        into[group] = pair if old is None else tuple(np.concatenate(x) for x in zip(old, pair))
    return into


def agree(got, network, ms):
    """The same spikes as the engine gives with no window."""
    alone = Engine(network) if isinstance(network, dict) else network
    if alone.time < ms:
        alone.run(ms - alone.time)
    total = 0
    for group, (times, cells) in alone.spikes.items():
        mine = got.get(group, (np.empty(0), np.empty(0)))
        assert np.array_equal(mine[0], times) and np.array_equal(mine[1], cells), group
        total += len(times)
    return total


@pytest.mark.parametrize("name", ["pair", "split-layers", "two-areas", "pd14"])
def test_1_2_the_same_spikes_at_any_speed_and_with_pauses(name, runner):
    net = flat(name, **({"n": 2000} if name == "pd14" else {}))
    got = {}
    for slower, ms in ((30, 4), (5, 20), (0, 100)):
        runner.set_speed(slower)
        runner.play(net)
        reach(runner, ms)
        runner.pause()
        runner.wait()
        gather(runner, got)
    runner.step(net)
    runner.step(net, 7)
    runner.wait()
    assert agree(gather(runner, got), net, runner.time) > 50


def test_1_3_steps_and_pauses(runner):
    net = flat()
    runner.step(net), runner.wait()
    assert runner.time == 0.1 and not runner.playing
    runner.step(net, 2.5), runner.wait()
    assert runner.time == 2.6
    runner.play(net), runner.wait()
    runner.pause(), runner.wait()
    was = runner.time
    time.sleep(0.05)
    assert runner.time == was > 2.6


def test_1_1_it_keeps_the_speed(runner):
    net = flat()
    runner.set_speed(20)
    runner.play(net), runner.wait()
    began, start = runner.time, time.perf_counter()
    time.sleep(1)
    took = (time.perf_counter() - start) * 1000
    assert runner.time - began == pytest.approx(took / 20, rel=0.15)
    assert runner.speed == pytest.approx(20, rel=0.15)


def test_1_6_slower_when_it_cannot_keep_up(runner):
    net = network(8000)
    runner.set_speed(0.01)
    runner.play(net), runner.wait()
    time.sleep(1)
    assert runner.speed > 0.02
    runner.set_speed(1000), runner.wait()
    was = runner.time
    time.sleep(0.3)
    assert runner.time - was < 1            # and it does not try to catch up afterwards


def test_1_4_a_build_can_be_cancelled(runner):
    runner.play(network(12000))
    while not runner.progress[0]:
        time.sleep(0.001)
    runner.pause(), runner.wait()
    assert runner.net is None and not runner.playing and not runner.building and not runner.error
    runner.step(flat()), runner.wait()
    assert runner.time == 0.1


def test_start_over_gives_the_same_spikes(runner):
    net = network()
    runner.step(net, 40), runner.wait()
    runner.pulse(net, "L4.exc", 4, 3, 100)
    runner.step(net, 20), runner.wait()
    first = runner.run
    runner.start_over(net), runner.wait()
    assert runner.time == 0 and runner.run == first + 1
    gather(runner)
    runner.step(net, 60), runner.wait()
    assert agree(gather(runner), net, 60) > 50


def change(net, path, **values):
    out = copy.deepcopy(net)
    for item in [*out["populations"], *out["wires"], *out["devices"]]:
        if item["path"] == path:
            for key, value in values.items():
                item["model"][key] = value if key in item.get("model", ()) else item.__setitem__(key, value)
    return out


def edited(net, path, key, value):
    out = copy.deepcopy(net)
    [item] = [i for i in [*out["populations"], *out["wires"], *out["devices"]] if i["path"] == path]
    (item["model"] if "model" in item else item)[key] = value
    return out


LIVE = [("L4.exc", "threshold", -51), ("L4.exc-to-L4.exc", "weight", 120), ("L4.exc-to-L23.exc", "delay", 4),
        ("background.L4.exc", "rate", 7), ("background.L4.exc-to-L4.exc", "weight", 80)]


@pytest.mark.parametrize("path, key, value", LIVE)
def test_2_1_a_change_is_used_from_the_next_step(path, key, value, runner):
    net = network()
    new = edited(net, path, key, value)
    runner.step(net, 30)
    runner.change(new)
    runner.step(new, 30), runner.wait()
    alone = Engine(net)
    alone.run(30)
    assert alone.update(new) is None
    assert runner.run == 1 and agree(gather(runner), alone, 60)
    runner.start_over(new), runner.wait()           # now with the new value from the start
    gather(runner)
    runner.step(new, 30), runner.wait()
    agree(gather(runner), new, 30)


def test_2_3_what_starts_over_and_what_does_not(runner):
    net = network()
    runner.set_speed(1000)
    runner.play(net), runner.wait()
    runner.step(net, 5), runner.wait()
    runner.play(net), runner.wait()
    new = edited(net, "L4.exc-to-L4.exc", "p", 0.02)
    runner.change(new), runner.wait()
    assert runner.playing and runner.time < 5 and "chance of connecting" in runner.notice
    runner.took = 9                                 # one that was slow to build waits for Run
    runner.change(net), runner.wait()
    assert not runner.playing and runner.net is None and runner.time == 0
    runner.step(net, 5), runner.wait()
    run = runner.run
    probe = copy.deepcopy(net)
    probe["devices"].append({"path": "p", "kind": "probe", "on": "L4.exc", "cell": 1})
    runner.change(probe), runner.wait()
    assert runner.run == run and runner.time == 5


def test_a_change_at_0_ms_also_changes_where_the_cells_start(runner):
    net = flat()
    runner.step(net, 1)
    runner.start_over(net)
    new = edited(net, "L5.exc", "E_leak", -66)
    for p in new["populations"]:
        p["start_voltage"] = p["model"]["E_leak"]
    runner.change(new)
    runner.step(new, 50), runner.wait()
    assert agree(gather(runner), new, 50)


def test_2_5_a_pulse(runner):
    net = flat()
    net["devices"][0]["size"] = 0
    runner.step(net, 10)
    runner.pulse(net, "L5.exc", 4, 3, 100)
    runner.step(net, 20), runner.wait()
    times, cells = gather(runner)["L5.exc"]
    assert sorted(set(times)) == [10.1, 13.1, 16.1, 19.1] and len(times) == 4 * 80
    runner.pulse(net, "L5.exc", 2, 5, 25)
    runner.step(net, 20), runner.wait()
    times, cells = gather(runner)["L5.exc"]
    assert len(times) == 2 * 20 and len(set(cells)) == 20           # the same cells both times
    again = Engine(net)
    again.play(runner.net.edits)
    again.run(50 - again.time)
    assert (again["L5.exc"].v == runner.net["L5.exc"].v).all()


def test_problems_are_said(runner, tmp_path, monkeypatch):
    net = edited(flat(), "L5.exc", "name", "plugin:Mine")
    net["populations"][0]["model"] = {"name": "plugin:Mine"}
    runner.models = lambda: str(tmp_path)
    runner.play(net), runner.wait()
    assert '"Mine" is not in your Models folder' in runner.error and not runner.playing
    (tmp_path / "bad.py").write_text("x = 1\nprint(y)\n")
    runner.play(net), runner.wait()
    assert "bad.py" in runner.error and "line 2" in runner.error
    (tmp_path / "bad.py").unlink()
    (tmp_path / "mine.py").write_text(
        "class Mine:\n    settings = {'C': 250, 'tau': 10, 'rest': -65}\n    resting = 'rest'\n"
        "    def slope(self, v, current, s): return (s.rest - v) / s.tau + current / s.C\n"
        "    def spikes(self, v, s): return v >= -50\n    def after_spike(self, v, s): return s.rest\n")
    runner.step(net, 30), runner.wait()
    assert not runner.error and runner.time == 30
    monkeypatch.setattr(R, "find_engine", lambda: None)
    runner.change(network()), runner.play(network()), runner.wait()
    assert "Install" in runner.error or "install" in runner.error


@pytest.mark.parametrize("saving", [(2, 50, None), (10, 1000, None), (None, 0, 0), (None, 0, 40)])
def test_6_6_saving_changes_no_spike(saving, runner):
    net = network()
    runner.set_saving(*saving)
    got = {}
    for _ in range(6):
        runner.step(net, 50), runner.wait()
        gather(runner, got)
    assert agree(got, net, 300) > 500


def test_random_jobs_never_break_it(runner):
    nets = [network(), edited(network(), "L4.exc-to-L4.exc", "weight", 60), network(300), flat()]
    rng = np.random.default_rng(4)
    for _ in range(300):
        net = nets[rng.integers(4)]
        [lambda: runner.play(net), runner.pause, lambda: runner.step(net), lambda: runner.step(net, 3),
         lambda: runner.start_over(net), lambda: runner.change(net), runner.take,
         lambda: runner.pulse(net, net["groups"][0]["path"], 3, 1, 50),
         lambda: runner.set_speed(float(rng.choice([0, 1, 100])))][rng.integers(9)]()
        time.sleep(rng.random() * 0.004)
    runner.wait()
    assert not runner.error, runner.error
    runner.start_over(nets[0]), runner.wait()
    gather(runner)
    runner.step(nets[0], 30), runner.wait()
    agree(gather(runner), nets[0], 30)


# -- the glow ------------------------------------------------------------------------

def test_3_1_the_table_in_the_spec():
    for share, percent in ((0.005, 16), (0.02, 32), (0.1, 71), (0.2, 100), (0.9, 100)):
        assert round(100 * bright(share, 20, "root")) == percent
    assert bright(0.05, 20, "straight") == 0.25


def test_3_2_spikes_fade_and_none_is_missed():
    e = np.exp
    assert rise(0, 0, 5, np.array([0.0]), 5, 10) == (pytest.approx(0.1 * e(-1)), pytest.approx(0.1))
    level, peak = rise(0.5, 0, 10, np.array([5.0, 5.0, 7.5]), 5, 10)
    assert level == pytest.approx(0.5 * e(-2) + 0.2 * e(-1) + 0.1 * e(-0.5))
    assert peak == pytest.approx(0.5 * e(-1) + 0.2)
    burst = np.concatenate([np.full(30, 100.0), [9000.0]])          # long ago, in one very late picture
    level, peak = rise(0, 0, 10000, burst, 5, 100)
    assert peak == pytest.approx(0.3) and level < 1e-9
    many, few = 0.4, 0.4
    when = np.sort(np.random.default_rng(1).random(400) * 3000)
    many = rise(0.4, 0, 3000, when, 5, 50)[0]
    for a in range(0, 3000, 10):
        few = rise(few, a, a + 10, when[(when > a) & (when <= a + 10)], 5, 50)[0]
    assert many == pytest.approx(few)


def test_3_3_groups_boxes_and_halves():
    places = Places(flat("split-layers"))
    assert list(places.boxes) == ["whole", "split"] and "L23" in places.boxes["split"]
    assert places.under("split/L23.exc") == ["split/L23.exc@L2", "split/L23.exc@L3"]
    assert len(places.under("whole")) == 8 and places.under("whole")[0].startswith("whole/L23")
    glow = Glow(places)
    n = glow.sizes[("whole", "L4")]
    glow.add(1.0, {"whole/L4.exc": (np.array([1.0, 1.0]), np.array([0, 3]))}, 5)
    lit = glow.brightness(20, "straight")
    assert lit[("whole", "L4")] == pytest.approx(2 / n / 0.2) and {k for k, v in lit.items() if v > 0} == {("whole", "L4"), "whole/L4.exc"}
    areas = Places(flat("two-areas"))
    assert {"relay_first", "trn", ("area1", "L4"), ("area2", "L6")} <= set(areas.lights)
    apart = read(EXAMPLES / "pd14.col.json") | {"n": 900}
    apart["layers"][0]["mode"] = "apart"
    places = Places(flatten(EXAMPLES / "pd14.col.json", apart))
    glow, edge = Glow(places), places.parts["L23.exc@L3"][0][1]
    glow.add(1.0, {"L23.exc": (np.array([1.0]), np.array([edge]))}, 5)
    assert glow.peak["L23.exc@L3"] > 0 and glow.peak["L23.exc@L2"] == 0


def test_history():
    history, rng = History(["a"]), np.random.default_rng(2)
    times, cells = np.sort(rng.random(3000) * 100), rng.integers(0, 50, 3000)
    for i in range(0, 3000, 37):
        history.add(times[min(i + 36, 2999)], {"a": (times[i:i + 37], cells[i:i + 37])})
    for a, b, low, high in ((0, 100, 0, None), (20, 30, 0, None), (20, 90, 10, 20)):
        mine = (times > a) & (times <= b) & (cells >= low) & (cells < (high or 50))
        got = history.get("a", a, b, low, high)
        assert np.array_equal(got[0], times[mine]) and np.array_equal(got[1], cells[mine] - low)
    history.drop(80)
    assert np.array_equal(history.get("a", 80, 100)[0], times[times > 80]) and history.data["a"][2] < 1000


def test_settings_that_make_no_sense_count_as_missing():
    assert all(watch({}, name) == usual for name, usual in WATCH.items())
    for name, bad in (("slower", -1), ("slower", "x"), ("fade", 0), ("save", 1), ("curve", "x"), ("keep", True),
                      ("full", float("inf")), ("pulse_group", 3)):
        assert watch({name: bad}, name) == WATCH[name]
    assert watch({"slower": 0}, "slower") == 0 and watch({"keep": 7.0}, "keep") == 7


def test_a_pulse_goes_through_the_layers():
    """Averaged over 20 pulses into the thalamus of two-areas, with calm on: L4 first, then L2/3 and L5.

    This network also bursts by itself. So every stretch is run twice from the same moment, with and
    without the pulse, and what counts is how many spikes the pulse added.
    """
    network = flat("two-areas", calm=True)
    net = Engine(network, save_every=1, keep=100)
    net.run(300)                                    # its own stimulator is done by then
    cells = {g["path"]: g["cells"] for g in network["groups"]}
    layers, bins = [f"area1/{name}.exc" for name in ("L4", "L23", "L5")], np.arange(0, 12.05, 0.1)
    added, usual = {g: np.zeros(120) for g in layers}, dict.fromkeys(layers, 0)
    for _ in range(20):
        start = net.time
        net.run(12)
        for g in layers:
            times = net[g].recent(start)[0] - start - 0.05
            added[g] -= np.histogram(times, bins)[0]
            usual[g] += len(times)
        net.back(12)
        for _ in range(4):
            net["relay_first"].fire()
            net.run(3)
        for g in layers:
            added[g] += np.histogram(net[g].recent(start)[0] - start - 0.05, bins)[0]
        net.run(48)
    half = {}
    for g in layers:
        first = np.cumsum(added[g])[:60]            # the first 6 ms, before inhibition answers
        half[g] = np.argmax(first > first.max() / 2) * 0.1
        assert added[g].sum() > usual[g] and added[g].sum() / 20 / cells[g] > 0.2, g
    assert half[layers[0]] < half[layers[1]] and half[layers[0]] < half[layers[2]], half
    print(half, {g: (added[g].sum() / 20 / cells[g], usual[g] / 20 / cells[g]) for g in layers})


# -- going back and repeating -----------------------------------------------------------

def follow(runner, seen=None):
    """What the window would show, going back included."""
    seen = {} if seen is None else seen
    _, _, new, _, cut = runner.take()
    for group in list(seen) if cut is not None else ():
        keep = seen[group][0] <= cut
        seen[group] = tuple(x[keep] for x in seen[group])
    for group, pair in new.items():
        old = seen.get(group)
        seen[group] = pair if old is None else tuple(np.concatenate(x) for x in zip(old, pair))
    return seen


def test_6_2_going_back_and_on_again_gives_the_same_spikes(runner):
    net = network()
    for saving in ((10, 1000, None), (5, 20, None), (None, 0, 1000)):
        runner.set_saving(*saving)
        runner.start_over(net), runner.wait()
        seen, rng = follow(runner, {}), np.random.default_rng(1)
        runner.step(net, 60)
        for _ in range(12):
            runner.wait()
            follow(runner, seen)
            runner.back(rng.random() * runner.time, net)
            runner.step(net, float(rng.integers(1, 30)))
        runner.wait()
        seen = follow(runner, seen)
        assert not runner.error and agree(seen, net, runner.time) > 20


def test_6_4_going_back_uses_the_values_of_now_and_drops_later_pulses(runner):
    net = network()
    new = edited(net, "L4.exc-to-L4.exc", "weight", 200)
    runner.step(net, 20)
    runner.pulse(net, "L4.exc", 4, 3, 50)
    runner.step(net, 20)
    runner.change(new)
    runner.pulse(new, "L5.exc", 2, 3, 100)
    runner.step(new, 10)
    runner.back(24, new)                            # half way through the first pulse
    runner.step(new, 20), runner.wait()
    got, alone = follow(runner), Engine(net)
    cells = next(e["cells"] for e in runner.net.edits if e.get("fire"))
    for ms, do in ((20, "fire"), (23, "fire"), (24, "change"), (26, "fire"), (29, "fire")):
        alone.run(ms - alone.time)
        alone["L4.exc"].fire(cells) if do == "fire" else alone.update(new)
    alone.run(44 - alone.time)
    agree(got, alone, 44)
    assert [e.kind for e in runner.log.events] == ["pulse", "change"] and runner.log.events[1].step == 240


def events_of(runner):
    return [(e.step, e.kind, e.data) for e in runner.log.events]


@pytest.mark.parametrize("seed", range(4))
def test_8_6_random_runs_repeat_exactly(seed, runner, tmp_path):
    """Pulses, changes, single cells and jumps back, then repeated from the saved list."""
    import json
    from workbench.repeat import from_file, to_file
    path, chip = EXAMPLES / "pd14.col.json", read(EXAMPLES / "pd14.col.json") | {"n": 400}
    rng = np.random.default_rng(seed)
    net = flatten(path, chip)
    runner.step(net, 5, chip)
    for _ in range(25):
        do = rng.integers(6)
        if do == 0:
            runner.pulse(net, str(rng.choice(["L4.exc", "L5.exc"])), int(rng.integers(1, 5)), float(rng.integers(1, 5)),
                         float(rng.choice([20, 100])), chip)
        elif do == 1:
            chip = copy.deepcopy(chip)
            chip["wires"][int(rng.integers(20))]["weight"] = float(rng.integers(10, 200))
            net = flatten(path, chip)
            runner.change(net, chip)
        elif do == 2:
            runner.set_cell("L4.exc", int(rng.integers(50)), {"threshold": float(rng.integers(-60, -45))})
        elif do == 3:
            runner.wait()
            runner.back(rng.random() * runner.time, net, chip)
        else:
            runner.step(net, float(rng.integers(1, 15)), chip)
    runner.step(net, 20, chip), runner.wait()
    assert not runner.error, runner.error
    seen, end, done = follow(runner), runner.time, events_of(runner)
    saved = json.loads(json.dumps(to_file(runner.log)))
    other = Runner()
    other.slower = 0
    try:
        first, start, events, same = from_file(saved, path)
        assert same
        other.repeat(first, start, events, play=False)
        other.wait()
        for piece in (end / 3, end - round(end / 3, 1)):
            for _ in range(round(piece / 0.1)):
                other._do(other._run, 1)
        other.wait()
        assert not other.error and other.time == pytest.approx(end)
        again = follow(other)
        assert sum(len(t) for t, _ in seen.values()) > 50
        nothing = np.empty(0), np.empty(0)
        for group in {*seen, *again}:
            seen[group], again[group] = seen.get(group, nothing), again.get(group, nothing)
            assert np.array_equal(seen[group][0], again[group][0]) and np.array_equal(seen[group][1], again[group][1])
        assert events_of(other) == done
    finally:
        other.close()


def test_doing_something_ends_a_repeat(runner):
    from workbench.runner import Event
    net = network()
    runner.repeat(net, None, [Event(100, "pulse", ("L4.exc", 1, 1, 100)), Event(500, "pulse", ("L5.exc", 1, 1, 100))],
                  play=False)
    runner.wait()
    runner.step(net, 20), runner.wait()
    assert runner.repeating and len(runner.log.events) == 1
    runner.pulse(net, "L6.exc", 1, 1, 100), runner.wait()
    assert not runner.repeating and [e.data[0] for e in runner.log.events] == ["L4.exc", "L6.exc"]


def test_differences_between_drawings():
    from workbench.repeat import apply, difference
    rng = np.random.default_rng(0)

    def thing(deep=0):
        kind = rng.integers(5) if deep < 3 else rng.integers(3)
        return [None, True, float(rng.integers(3))][kind] if kind < 3 else \
            {str(k): thing(deep + 1) for k in rng.choice(6, 3, replace=False)} if kind == 3 else \
            [thing(deep + 1) for _ in range(rng.integers(4))]
    for _ in range(300):
        old, new = ({"a": thing(), "b": [thing(), thing()]} for _ in range(2))
        kept = copy.deepcopy(old)
        assert apply(old, difference(old, new)) == new and old == kept and difference(new, new) == []
    assert difference({"a": 1}, {"a": True}) == [[["a"], True]]


def test_a_probe_and_one_cell(runner):
    net = network()
    runner.step(net, 5)
    probe = copy.deepcopy(net)
    probe["devices"].append({"path": "p", "kind": "probe", "on": "L4.exc", "cell": 3})
    runner.step(probe, 5)
    runner.watch_cell("L4.exc", 3), runner.wait()
    began, rows = runner.traces["p"]
    assert began == 5 and rows.shape == (50, 1) and rows[-1, 0] == runner.net["L4.exc"].v[3]
    path, cell, when, volts, settings = runner.cell_now
    assert (path, cell, when) == ("L4.exc", 3, 10) and volts[0] == rows[-1, 0] and settings["threshold"] == -50
    runner.set_cell("L4.exc", 3, {"threshold": -52}), runner.wait()
    assert runner.cell_now[4]["threshold"] == -52
    runner.partners(probe, "L4.exc", 3, True), runner.wait()
    assert runner.found[0] == ("L4.exc", 3, True) and sum(len(w["cells"]) for w in runner.found[1]) > 5
    runner.set_cell("L4.exc", 3, {"threshold": float("nan")}), runner.wait()
    assert runner.error and runner.net is not None      # one bad value never costs the run
