"""4.5: a neuron model can be swapped without touching anything else."""

import numpy as np
import pytest

from chips import chip, current, pop, run, wire


class Izhikevich:
    settings = {"C": {"default": 100, "above": 0, "unit": "pF"}, "k": 0.7, "v_rest": -60, "v_threshold": -40,
                "a": 0.03, "b": -2, "c": -50, "d": 100, "v_peak": 35}
    variables = {"u": lambda v, s: s.b * (v - s.v_rest)}
    resting = "v_rest"

    def slope(self, v, u, current, s):
        return ((s.k * (v - s.v_rest) * (v - s.v_threshold) - u + current) / s.C,
                s.a * (s.b * (v - s.v_rest) - u))

    def spikes(self, v, u, s):
        return v >= s.v_peak

    def after_spike(self, v, u, s):
        return s.c, u + s.d


class WithSlopeChange(Izhikevich):
    def slope_change(self, v, u, current, s):
        return ((s.k * (2 * v - s.v_rest - s.v_threshold) / s.C, -1 / s.C, 1 / s.C), (s.a * s.b, -s.a, 0))


class Leaky:
    settings = {"C": 250, "tau": 10, "rest": -65, "threshold": -50, "refractory": 2}
    resting = "rest"

    def slope(self, v, current, s):
        return (s.rest - v) / s.tau + current / s.C

    def spikes(self, v, s):
        return v >= s.threshold

    def after_spike(self, v, s):
        return s.rest


def network(name, parts=2, solver="auto", **more):
    model = {"name": name, "C": {"dist": "gaussian", "mean": 100, "variance": 100}, **more}
    return chip(pop("a", 20, "pyramidal", parts=parts, model=model, solver=solver), pop("b", 5, model=model),
                wires=[wire("ab", "a", "b", p=0.5, weight=100, delay=1),
                       wire("ba", "b", "a", p=0.5, weight=200, site={"distance": 1})],
                inputs=[current({"dist": "gaussian", "mean": 300, "variance": 900})])


@pytest.mark.parametrize("model, parts, solver", [(Izhikevich, 2, "auto"), (Izhikevich, 2, "rk4"),
                                                  (WithSlopeChange, 2, "auto"), (WithSlopeChange, 9, "implicit")])
def test_4_5_izhikevich_again_gives_the_same_spikes(model, parts, solver):
    ours = run(network("izhikevich", parts, solver))
    theirs = run(network("plugin:again", parts, solver), models={"again": model})
    for net in (ours, theirs):
        net.run(120)
        net["a"].set(k=0.8, cells=[1, 2])
        net.run(30)
        net.back(40)
        net.run(10)
    assert len(ours["a"].spikes[0]) > 50
    for path in ("a", "b"):
        assert all((x == y).all() for x, y in zip(ours[path].spikes, theirs[path].spikes))
    assert np.allclose(ours["a"].parts_v, theirs["a"].parts_v, atol=1e-6)
    assert ours["a"].solver == theirs["a"].solver


def test_a_model_with_a_refractory_time():
    net = run(chip(pop(model={"name": "plugin:leaky"}), inputs=[current(500)]), models={"leaky": Leaky})
    net.run(100)
    steps = np.rint(np.diff(net["a"].spikes[0]) / 0.1)
    assert set(steps) == {159}          # the same as the built-in one


def test_the_model_must_be_passed_in():
    with pytest.raises(ValueError, match='Pass it in.*"again"'):
        run(network("plugin:again"))


@pytest.mark.parametrize("settings, words", [({"treshold": 1}, 'no setting "treshold"')])
def test_unknown_settings(settings, words):
    with pytest.raises(ValueError, match=words):
        run(network("plugin:again", **settings), models={"again": Izhikevich})


def test_a_mistake_in_a_model_is_passed_on():
    class Broken(Leaky):
        def slope(self, v, current, s):
            return v[:0]

    class Failing(Leaky):
        def slope(self, v, current, s):
            return v / s.taau
    cell = chip(pop("a", 3, model={"name": "plugin:x"}))
    with pytest.raises(Exception, match="broadcast|shape"):
        run(cell, models={"x": Broken}).step()
    with pytest.raises(AttributeError, match="taau"):
        run(cell, models={"x": Failing}).step()


def test_implicit_needs_the_slope_change():
    with pytest.raises(ValueError, match="how its slope changes"):
        run(network("plugin:again", solver="implicit"), models={"again": Izhikevich})
    with pytest.raises(ValueError, match="largest safe step"):
        run(network("plugin:again", parts=40), models={"again": Izhikevich})
