"""Numbers worked out before the engine existed. Never change one to make a test pass.

The test decides the setup: where the reference has no dendrite, neither does the test.
"""

import numpy as np
import pytest

from colengine import _engine
from colfile import make_seed
from chips import EXAMPLES, chip, current, pop, run, wire
from colengine import Engine

DEEP = {"model": {"name": "lif", "threshold": 1000}}       # a cell that never spikes
KEY = make_seed(42, "L5.exc", "threshold")


def test_philox():
    ones = 2**32 - 1
    assert [f"{x:08x}" for x in _engine.philox([0] * 4, 0, 0)] == ["6627e8d5", "e169c58d", "bc57ac4c", "9b00dbd8"]
    assert [f"{x:08x}" for x in _engine.philox([ones] * 4, ones, ones)] == [
        "408f276d", "41c83b0e", "a20bc7c6", "6d5451fd"]


def test_uniform_and_gaussian():
    assert _engine.uniform(KEY, 0) == 0.5632430462147604
    assert _engine.uniform(KEY, 1) == 0.4836274363015331
    assert _engine.gaussian(_engine.uniform(KEY, 0)) == pytest.approx(0.159196695120, abs=1e-12)
    assert _engine.gaussian(_engine.uniform(KEY, 1)) == pytest.approx(-0.041051458319, abs=1e-12)


def test_wiring_of_pair():
    w1 = Engine(EXAMPLES / "pair.col.json")["w1"]
    assert len(w1.pairs) == 96
    assert w1.pairs[:4].tolist() == [[0, 9], [2, 6], [5, 9], [5, 16]]
    assert w1.pairs[-1].tolist() == [79, 17]
    assert w1.weight[:3] == pytest.approx([90.777436, 101.684649, 77.025121], abs=1e-6)


def steady(size, cell, **more):
    """Runs with a current that is on from time 0."""
    net = run(chip(cell, inputs=[current(size, **more)]))
    net.step()                          # the stimulator's wire takes one step to arrive
    net["a"].set(v=net._plan.populations[0].first_voltage)
    return net


def test_level_1_lif_rate():
    net = steady(500, pop())
    net.run(1000)
    times, _ = net["a"].spikes
    steps = np.rint(times / 0.1).astype(int) - 1
    assert steps[0] == 139
    assert set(np.diff(steps)) == {159}
    assert len(steps) == 63


@pytest.mark.parametrize("solver", ["exact", "implicit"])
@pytest.mark.parametrize("parts, soma, tip", [
    (2, 3.331859, 6.646121), (3, 3.321447, 8.525975), (9, 3.318093, 9.983125),
    (33, 3.317882, 10.353950), (129, 3.317869, 10.447068)])
def test_level_2_dendrite_steady_state(parts, soma, tip, solver):
    if solver == "exact" and parts > 33:
        pytest.skip("slow to prepare, and no different")
    cell = pop(kind="pyramidal", parts=parts, solver=solver, **DEEP)
    net = run(chip(cell, inputs=[current(100, site={"distance": 1})]))
    net.run(400)
    v = net["a"].parts_v[0] + 65
    assert (v[0], v[-1]) == pytest.approx((soma, tip), abs=2e-6)


def test_level_2_izhikevich_one_part():
    def spikes(step):
        net = run(chip(pop(model={"name": "izhikevich"}), inputs=[current(100, delay=step)], run={"step": step}))
        net.run(1000)
        assert net["a"].solver == "rk2"
        return net["a"].spikes[0] - step
    assert spikes(0.1)[:3] == pytest.approx([48.2, 121.7, 197.6], abs=1e-6)
    assert len(spikes(0.1)) == 13
    assert spikes(0.01)[:3] == pytest.approx([48.181, 121.645, 197.767], abs=0.05)


def test_level_2_izhikevich_against_published_values():
    """The published regular spiking cell has no dendrite: 50 pA to fire, 80 MOhm."""
    sizes = [1, 50, 53, 60, 80, 100]
    cells = [pop(f"c{size}", model={"name": "izhikevich"}) for size in sizes]
    net = run(chip(*cells, inputs=[current(size, f"c{size}") for size in sizes]))
    net.run(5000)
    assert net["c1"].v[0] + 60 == pytest.approx(0.08, abs=0.005)        # mV for 1 pA is GOhm
    assert len(net["c50"].spikes[0]) == 0 < len(net["c53"].spikes[0])
    for size, rate in ((60, 4.4), (80, 8.9), (100, 13.1)):
        times = net[f"c{size}"].spikes[0]
        assert 1000 / np.diff(times)[1:].mean() == pytest.approx(rate, abs=0.1)


def test_level_2_izhikevich_with_its_dendrite():
    def spikes(step):
        net = run(chip(pop(kind="pyramidal", model={"name": "izhikevich"}),
                       inputs=[current(100, delay=step)], run={"step": step}))
        net.run(1000)
        return net["a"].spikes[0] - step
    coarse, fine = spikes(0.1), spikes(0.01)
    assert coarse[:2] == pytest.approx([92.786, 119.272], abs=0.3)
    assert len(fine) == 18
    assert fine[:2] == pytest.approx([92.786, 119.272], abs=0.3)
    assert fine[2] == pytest.approx(201.859, abs=3)


def one_spike(target, source="stellate", **more):
    """A cell made to spike once, wired to a target that never does."""
    net = run(chip(pop("a", kind=source), pop("b", **DEEP | target),
                   wires=[wire(cells="all", weight=87.8, delay=1.5, **more)]))
    net["a"].set(v=0)
    net.step()
    assert net["a"].spiked.all()
    net.step(15)                        # after 15 steps the spike is there, but nothing has moved yet
    assert net["b"].v[0] == pytest.approx(-65, abs=1e-12)
    trace = []
    for _ in range(100):
        net.step()
        trace.append(net["b"].parts_v[0] + 65)
    return np.array(trace)


@pytest.mark.parametrize("synapse, target, more, peak, steps", [
    ("exponential", {}, {}, 0.149977, 16), ("alpha", {}, {}, 0.391845, 24),
    ("exponential", {"kind": "pyramidal"}, {"site": {"distance": 0.5}}, 0.114110, 30)])
def test_level_3_one_synapse(synapse, target, more, peak, steps):
    trace = one_spike(target, synapse={"shape": synapse, "tau": 0.5}, **more)
    assert trace[:, 0].max() == pytest.approx(peak, abs=1e-6)
    assert trace[:, 0].argmax() + 1 == steps
    if more:
        assert trace[:, 1].max() == pytest.approx(0.849550, abs=1e-6)
        assert trace[:, 1].argmax() + 1 == 7


def test_inhibition_is_the_same_size_with_the_other_sign():
    down = one_spike({}, source="pv", synapse={"shape": "exponential", "tau": 0.5})[:, 0]
    assert down.min() == pytest.approx(-0.149977, abs=1e-6)
