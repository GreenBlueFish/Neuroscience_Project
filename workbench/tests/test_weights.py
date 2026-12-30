"""Learning in the runner, with no window. Numbers are requirements of docs/stage-5.md."""

import copy
import json

import numpy as np
import pytest

pytest.importorskip("colengine", reason="the engine is not installed here")
from colfile import flatten, read
from workbench import weights as W
from workbench.repeat import from_file, to_file, weights_of
from workbench.runner import Runner

from .test_runner import EXAMPLES, runner  # noqa: F401

LESSON = EXAMPLES / "learn-4-patterns.col.json"
OWN = '''
class Oja:
    settings = {"rate": 0.002, "w_max": 1600}

    def fires(self, w, x, y, s):
        return w + s.rate * s.w_max * (x - w / s.w_max)
'''


def lesson(change=lambda chip: None):
    chip = copy.deepcopy(read(LESSON))
    change(chip)
    return flatten(LESSON, chip), chip


def ready(runner, **more):  # noqa: F811
    assert not runner.error, runner.error
    return runner.net["learns"].weight


def test_3_1_settings_change_and_what_was_learned_stays(runner):  # noqa: F811
    net, chip = lesson()
    runner.step(net, 2000, chip), runner.wait()
    w = ready(runner)
    other, new = lesson(lambda c: c["wires"][0]["learning"].update(a_plus=0.02))
    runner.change(other, new), runner.wait()
    assert (ready(runner) == w).all() and runner.run == 1 and runner.time == 2000
    assert len(runner.firing["learns"].shares) == 20
    other, new = lesson(lambda c: c["wires"][0].update(weight=700))
    runner.change(other, new), runner.wait()
    assert (ready(runner) == 700).all() and runner.run == 1 and not runner.firing["learns"].shares
    other, new = lesson(lambda c: c["populations"][1].update(cells=11))
    runner.change(other, new), runner.wait()
    assert runner.net is None and "number of cells" in runner.notice and not runner.unsaved


def test_the_switch_stays_as_it_was_left(runner):  # noqa: F811
    net, chip = lesson()
    runner.set_learning(False)
    runner.step(net, 500, chip), runner.wait()
    w = ready(runner)
    assert not runner.learned and not runner.unsaved and (w == runner.net["learns"].first_weight.astype(np.float32)).mean() < 2
    runner.start_over(net, chip)
    runner.step(net, 500, chip), runner.wait()
    assert (ready(runner) == w).all() and [e.kind for e in runner.log.events] == ["learning"]
    runner.set_learning(True)
    runner.step(net, 500, chip), runner.wait()
    assert (ready(runner) != w).any() and runner.unsaved


def test_3_3_going_back_with_learning(runner):  # noqa: F811
    net, chip = lesson()
    runner.watch_weights(["learns"])
    runner.step(net, 3000, chip), runner.wait()
    w = ready(runner)
    assert [t for t, *_ in runner.weights.rows["learns"]] == [100.0 * i for i in range(31)]
    mean, low, high = runner.weights.rows["learns"][-1][1:]
    assert mean == pytest.approx(w.mean()) and low < mean < high
    assert 1900 < runner.earliest <= 2010
    runner.take()
    runner.back(2503.7, net, chip), runner.wait()
    assert runner.time == 2500 and (ready(runner) == w).all() and not runner.log.exact
    assert runner.weights.rows["learns"][-1][0] == 2500 and len(runner.firing["learns"].shares) == 25
    runner.step(net, 100, chip), runner.wait()
    assert runner.time == 2600 and runner.weights.rows["learns"][-1][0] == 2600
    runner.back(300, net, chip), runner.wait()
    assert runner.time == 2600 and "only run on from" in runner.said and not runner.error
    assert weights_of(to_file(runner.log), LESSON) == (None, "it went on from an earlier moment after learning")


def test_3_7_saving_and_starting_from_saved_weights(runner, tmp_path):  # noqa: F811
    path = tmp_path / "a.col.json"
    path.write_bytes(LESSON.read_bytes())
    file = tmp_path / "a.weights.npz"
    net, chip = lesson()
    runner.step(net, 1000, chip), runner.wait()
    w, first = ready(runner), None
    runner.save_weights(file), runner.wait()
    assert not runner.unsaved and "1,000.0 ms are saved in a.weights.npz" in runner.said
    runner.step(net, 100, chip), runner.wait()
    assert runner.unsaved
    runner.start_over(net, chip, file), runner.wait()
    assert runner.time == 0 and (ready(runner) == w).all() and not runner.unsaved
    runner.step(net, 500, chip), runner.wait()
    after = ready(runner)

    saved = json.loads(json.dumps(to_file(runner.log)))
    assert weights_of(saved, path) == (file, "")
    first, start, events, same = from_file(saved, path)
    other = Runner()
    other.slower = 0
    try:
        other.repeat(first, start, events, play=False, weights=file)
        other.step(first, 500, start), other.wait()
        assert not other.error and (other.net["learns"].weight == after).all()
    finally:
        other.close()

    runner.start_over(net, chip), runner.wait()
    assert (ready(runner) == first_weights(net)).all()
    runner.save_weights(file), runner.wait()                    # replaced since
    assert "replaced" in weights_of(saved, path)[1]
    file.unlink()
    assert weights_of(saved, path) == (None, "the saved weights it began with are gone")
    saved["weights"]["file"] = "../../elsewhere.npz"            # never looked for anywhere else
    assert weights_of(saved, path)[0] is None


def first_weights(net):
    from colengine import Engine
    return Engine(net)["learns"].weight


def test_saved_weights_that_no_longer_fit(runner, tmp_path):  # noqa: F811
    file = tmp_path / "w.npz"
    net, chip = lesson()
    runner.step(net, 300, chip), runner.save_weights(file), runner.wait()
    other, new = lesson(lambda c: c["populations"][1].update(cells=12))
    runner.start_over(other, new, file), runner.wait()
    assert "do not fit any more" in runner.said and "starting weights are used" in runner.said and not runner.error
    runner.step(other, 100, new), runner.wait()
    assert runner.time == 100 and runner.start_from is None


def test_3_5_random_runs_with_learning_repeat_exactly(runner):  # noqa: F811
    rng = np.random.default_rng(5)
    net, chip = lesson()
    runner.step(net, 50, chip)
    for _ in range(25):
        do = rng.integers(5)
        if do == 0:
            runner.set_learning(bool(rng.random() < 0.6))
        elif do == 1:
            net, chip = lesson(lambda c, r=rng: (c["wires"][0]["learning"].update(a_plus=float(r.uniform(0, 0.03))),
                                                 c["devices"][0]["play"].update(wrong=float(r.uniform(0, 0.1)))))
            runner.change(net, chip)
        elif do == 2:
            runner.pulse(net, "out", 2, 3, 50, chip)
        else:
            runner.step(net, float(rng.integers(1, 200)), chip)
    runner.wait()
    w, end = ready(runner), runner.time
    first, start, events, same = from_file(json.loads(json.dumps(to_file(runner.log))), LESSON)
    other = Runner()
    other.slower = 0
    try:
        other.repeat(first, start, events, play=False)
        while other.time < end - 0.05:
            other._do(other._run, 7 if end - other.time > 1 else 1), other.wait()
        assert not other.error and (other.net["learns"].weight == w).all() and other.learning == runner.learning
    finally:
        other.close()


def test_1_7_a_rule_of_your_own_from_your_folder(runner, tmp_path):  # noqa: F811
    net, chip = lesson(lambda c: c["wires"][0].update(learning={"rule": "plugin:Oja", "rate": 0.01}))
    runner.step(net, 100, chip), runner.wait()
    assert 'learning rule "Oja" is not in your Models folder' in runner.error
    runner.error = ""
    (tmp_path / "mine.py").write_text(OWN)
    runner.models = lambda: str(tmp_path)
    runner.step(net, 3000, chip), runner.wait()
    w = ready(runner)
    assert np.abs(w - runner.net["learns"].first_weight).max() > 50 and runner.firing["learns"].shares


def test_3_8_how_often_cells_fire(runner):  # noqa: F811
    """The same counts as from every spike of the run at once, and the right words at three weights."""
    for scale, verdict in ((0.5, "little"), (1, "good"), (2, "much")):
        def change(c, scale=scale):
            weight = c["wires"][0]["weight"]
            weight["mean"], weight["variance"] = weight["mean"] * scale, weight["variance"] * scale**2
            c["wires"][0]["learning"]["w_max"] *= scale
        net, chip = lesson(change)
        runner.set_saving(None, 0, None)
        runner.start_over(net, chip)
        runner.step(net, 5000, chip), runner.step(net, 7033.3, chip), runner.wait()
        count = runner.firing["learns"]
        times, cells = runner.net["out"].spikes
        fired = np.zeros((121, 10), bool)
        fired[np.ceil(times / 100 - 1e-9).astype(int) - 1, cells] = True
        assert np.allclose(count.shares, fired[:120].mean(1))
        rounds, share, never, lately = count.result()
        assert (rounds, never) == (120, (~fired[:50].any(0)).sum()) and share == pytest.approx(fired[:50].mean())
        assert lately == pytest.approx(fired[70:120].mean())
        words, found = W.advice(count.result(), {})
        assert found == verdict and f"{share:.0%}" in words
    assert W.advice(count.result(), {"fires_most": 1})[1] == "good"
    assert "12 of the first 50" in W.advice((12, 0.3, 0, 0.3), {})[0]
    assert "3 cells never fired" in W.advice((60, 0.3, 3, 0.3), {})[0]


def test_firing_counts_do_not_depend_on_the_pieces():
    rng = np.random.default_rng(1)
    times, cells = np.sort(np.round(rng.uniform(0, 3000, 900), 1)), rng.integers(0, 30, 900)
    whole = W.Firing(20, 25, "g", 5, 20)
    whole.add({"g": (times, cells)}, 3000)
    parts = W.Firing(20, 25, "g", 5, 20)
    edges = [0, *np.sort(np.round(rng.uniform(0, 3000, 60), 1)), 3000]
    for a, b in zip(edges, edges[1:]):
        some = (times > a) & (times <= b)
        parts.add({"g": (times[some], cells[some])} if some.any() else {}, b)
    assert parts.shares == whole.shares and parts.result() == whole.result() and len(whole.shares) == 119


def test_the_curve_is_the_rule():
    rule = read(LESSON)["wires"][0]["learning"]
    (late, down), (early, up) = W.curve(rule)
    assert down[-1] == -rule["a_minus"] and up[0] == rule["a_plus"]
    assert up[np.searchsorted(early, 20)] == pytest.approx(rule["a_plus"] * np.exp(-1), rel=0.02)


def test_looking_at_one_wire(runner):  # noqa: F811
    net, chip = lesson()
    runner.look_at_wire("learns")
    runner.step(net, 1000, chip), runner.wait()
    wire, time, spread, (now, first), top = runner.wire_now
    assert (wire, time, top) == ("learns", 1000, 1600) and now.sum() == first.sum() == 1000
    assert spread[0] == pytest.approx(ready(runner).mean())
    runner.look_at_wire("excite"), runner.wait()
    assert runner.wire_now is None and not runner.error
